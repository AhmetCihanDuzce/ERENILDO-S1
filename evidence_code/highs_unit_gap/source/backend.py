"""Persistent HiGHS, checked options, exact witness checks, stage instrumentation."""
import os
for _key in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS']:
    os.environ[_key]='1'
from pathlib import Path
import math,sys,time
import numpy as np
import scipy.sparse as sp
from models import image,validate,bounds

class Unresolved(RuntimeError):pass
class Deadline(Unresolved):pass
class UnsafeScaling(Unresolved):pass
class Inconsistent(Unresolved):pass

class Backend:
    def __init__(self,model,engine='highs116',warm=True,seed=0,deadline=None,profile=False):
        self.model=model;self.warm=warm;self.deadline=deadline;self.profile=profile
        if engine=='highs116':
            sys.path.insert(0,str(Path(__file__).resolve().parent/'vendor'))
            import highspy as module
            self.mod=module;module.Highs.resetGlobalScheduler(True);self.H=module.Highs()
        elif engine=='scipy18':
            from scipy.optimize._highspy import _core as module
            self.mod=module;module._Highs.resetGlobalScheduler(True);self.H=module._Highs()
        else:raise ValueError(engine)
        H=self.H;m=self.mod;self.calls=0;self.records=[];self.last_x=None
        self.config={}
        options=dict(output_flag=False,threads=1,parallel='off',mip_rel_gap=0.,mip_abs_gap=0.,mip_feasibility_tolerance=1e-9,primal_feasibility_tolerance=1e-9,dual_feasibility_tolerance=1e-9,random_seed=int(seed),presolve='on')
        if engine=='highs116':
            # Disable only the enumeration presolve rule. Known feasible
            # pure-binary regions can otherwise be closed as infeasible.
            options['presolve_rule_off']=65536
        for name,value in options.items():
            status=H.setOptionValue(name,value)
            if status!=m.HighsStatus.kOk:raise RuntimeError(('Option rejected',name,status))
            status,actual=H.getOptionValue(name)
            if status!=m.HighsStatus.kOk or actual!=value:raise RuntimeError(('Option not applied',name,value,actual))
            self.config[name]=actual
        A=sp.csc_matrix(np.vstack([model.A,model.C]).astype(float));lp=m.HighsLp()
        lp.num_col_=model.nvar;lp.num_row_=A.shape[0]
        lp.col_cost_=np.zeros(model.nvar);lp.col_lower_=np.zeros(model.nvar);lp.col_upper_=np.ones(model.nvar)
        lp.row_lower_=np.r_[model.lo,np.full(model.p,-np.inf)];lp.row_upper_=np.r_[model.hi,np.full(model.p,np.inf)]
        lp.integrality_=[m.HighsVarType.kInteger]*model.nvar
        lp.a_matrix_.format_=m.MatrixFormat.kColwise;lp.a_matrix_.num_col_=model.nvar;lp.a_matrix_.num_row_=A.shape[0]
        lp.a_matrix_.start_=A.indptr.astype(np.int32);lp.a_matrix_.index_=A.indices.astype(np.int32);lp.a_matrix_.value_=A.data
        if H.passModel(lp)!=m.HighsStatus.kOk:raise RuntimeError('Model rejected')
        self.row0=len(model.A);self.idx=np.arange(model.nvar,dtype=np.int32)
        self.engine=engine;self.version=H.version();self.base_rows=H.getNumRow()
        self.bound_cache={False:bounds(model,False),True:bounds(model,True)} if model.spec['problem'] in ('KP','AP','TSP') else {False:bounds(model,False)}

    def set_bounds(self,upper):
        for j,u in enumerate(upper):
            result=self.H.changeRowBounds(self.row0+j,-np.inf,np.inf if u is None else float(u))
            if result!=self.mod.HighsStatus.kOk:raise RuntimeError('Bound rejected')

    def _prepare(self,upper):
        if self.deadline is not None:
            remain=self.deadline-time.perf_counter()
            if remain<=0:raise Deadline('Whole enumeration deadline')
            self.H.setOptionValue('time_limit',remain)
        if not self.warm:
            self.H.clearSolver()
        self.set_bounds(upper)
        start_supplied=False
        if self.warm and self.last_x is not None:
            try:validate(self.model,self.last_x,upper)
            except ValueError:pass
            else:
                status=self.H.setSolution(self.model.nvar,self.idx,np.asarray(self.last_x,dtype=float))
                if status!=self.mod.HighsStatus.kOk:raise RuntimeError('MIP start rejected')
                start_supplied=True
        return start_supplied

    def _finish(self,status,upper,label,elapsed,context,start_supplied,native=False):
        H=self.H;mod=self.mod;ms=H.getModelStatus();info=H.getInfo()
        row=dict(label=label,solver_s=elapsed,run_status=str(status),model_status=str(ms),bb_nodes=int(info.mip_node_count),simplex_iterations=int(info.simplex_iteration_count),ipm_iterations=int(info.ipm_iteration_count),mip_gap=float(info.mip_gap),primal_objective=float(info.objective_function_value),dual_bound=float(info.mip_dual_bound),mip_start_supplied=start_supplied,native_internal_stats_scope='last stage only' if native else 'one MILP',**(context or {}))
        self.records.append(row)
        if ms==mod.HighsModelStatus.kTimeLimit:raise Deadline('Stage time limit')
        if status!=mod.HighsStatus.kOk:raise Unresolved(('HiGHS run did not succeed',str(status),str(ms)))
        if ms==mod.HighsModelStatus.kInfeasible:self.last_x=None;return None,row
        if ms!=mod.HighsModelStatus.kOptimal:raise Unresolved(('No optimal certificate',str(ms)))
        raw=np.asarray(H.getSolution().col_value,dtype=float)
        if raw.shape!=(self.model.nvar,) or not np.all(np.isfinite(raw)):raise Inconsistent('Invalid primal vector')
        residual=float(np.max(np.abs(raw-np.rint(raw)),initial=0))
        if residual>self.config['mip_feasibility_tolerance']*1.01:raise Inconsistent(('Integrality residual',residual))
        x=np.rint(raw).astype(np.int64);y=validate(self.model,x,upper)
        row.update(integrality_residual=residual,y=list(y))
        self.last_x=x
        if H.getNumRow()!=self.base_rows:raise Inconsistent('Native objective constraints leaked across invocations')
        return (x,y),row

    @staticmethod
    def scaling(c,guard=True,valid_abs_bound=None):
        vals=[float(v) for v in c]
        if not all(math.isfinite(v) for v in vals):raise UnsafeScaling('Nonfinite objective coefficient')
        integer=all(isinstance(v,(int,np.integer)) for v in c)
        if integer:
            exact=[int(v) for v in c]
            if guard and any(int(float(v))!=v for v in exact):raise UnsafeScaling('Integer objective coefficient not representable exactly as a double')
            bound=max(abs(sum(min(v,0) for v in exact)),abs(sum(max(v,0) for v in exact))) if valid_abs_bound is None else int(valid_abs_bound)
            spacing=float(np.spacing(float(bound))) if bound else 0.
            if guard and spacing>=1.:raise UnsafeScaling('Conservative integer-unit resolution screen: objective-box spacing >= 1')
        else:bound=sum(abs(v) for v in vals);spacing=float(np.spacing(bound))
        return np.asarray(vals),dict(max_abs_coefficient=max(map(abs,vals),default=0.),objective_box_abs_bound=str(bound),objective_box_ulp=spacing)

    def solve(self,c,upper,label='',context=None,guard=True):
        try:values,scaling=self.scaling(c,guard,(context or {}).get('valid_objective_abs_bound'))
        except UnsafeScaling as e:
            e.diagnostic=dict(label=label,context=context,max_abs_integer_coefficient=str(max((abs(int(v)) for v in c),default=0)),objective_box_abs_bound=str(max(abs(sum(min(int(v),0) for v in c)),abs(sum(max(int(v),0) for v in c)))))
            raise
        if hasattr(self.H,'getNumLinearObjectives') and self.H.getNumLinearObjectives():self.H.clearLinearObjectives()
        supplied=self._prepare(upper)
        if self.H.changeColsCost(self.model.nvar,self.idx,values)!=self.mod.HighsStatus.kOk:raise RuntimeError('Objective rejected')
        self.calls+=1;t0=time.perf_counter();status=self.H.run();dt=time.perf_counter()-t0
        return self._finish(status,upper,label,dt,dict(context or {},**scaling),supplied)

    def native(self,upper):
        if not hasattr(self.H,'addLinearObjective'):raise RuntimeError('Native objective interface unavailable in '+self.version)
        self.H.clearLinearObjectives();supplied=self._prepare(upper)
        self.H.setOptionValue('blend_multi_objectives',False)
        for j in range(self.model.p-1,-1,-1):
            o=self.mod.HighsLinearObjective();o.priority=j;o.weight=1.;o.abs_tolerance=0.;o.rel_tolerance=0.;o.coefficients=self.model.C[j].astype(float)
            if self.H.addLinearObjective(o)!=self.mod.HighsStatus.kOk:raise RuntimeError('Native objective rejected')
        self.calls+=1;t0=time.perf_counter();status=self.H.run();dt=time.perf_counter()-t0
        # Some native-interface versions return kWarning when the first
        # objective detects an empty region. Confirm this through a separate
        # ordinary first-priority MILP before closing the PEA combination.
        if status==self.mod.HighsStatus.kWarning and self.H.getModelStatus()==self.mod.HighsModelStatus.kInfeasible:
            self.records.append(dict(label='native_warning_infeasible',solver_s=dt,run_status=str(status),model_status=str(self.H.getModelStatus()),bb_nodes=0,simplex_iterations=0,native_internal_stats_scope='unavailable after native warning',api_calls=1))
            self.H.clearLinearObjectives()
            confirmation,row=self.solve(list(map(int,self.model.C[-1])),upper,'native_first_stage_infeasibility_check')
            if confirmation is not None:raise Inconsistent('Native reported infeasible for an independently feasible first stage')
            return None,row
        result,row=self._finish(status,upper,'native',dt,dict(requested_priorities=self.model.p,api_calls=1),supplied,native=True)
        self.H.clearLinearObjectives()
        return result,row
