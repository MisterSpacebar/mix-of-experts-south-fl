"""Predeclared univariate reef baselines on fixed 2024 Jan–May target dates."""
from statistics import mean
from datetime import date,timedelta

def reef_experiment(rows):
    rows=sorted(rows,key=lambda r:r["date"])
    pairs=[(b["date"],float(a["water_temperature"]),float(b["water_temperature"]))
           for a,b in zip(rows,rows[1:]) if b["date"]<="2024-05-31" and
           date.fromisoformat(b["date"])-date.fromisoformat(a["date"])==timedelta(days=1)]
    tr=[p for p in pairs if p[0]<="2024-03-31"]
    va=[p for p in pairs if "2024-04-01"<=p[0]<="2024-04-30"]
    te=[p for p in pairs if "2024-05-01"<=p[0]<="2024-05-31"]
    if any(len(p)<n for p,n in ((tr,35),(va,15),(te,15))): return {},[]
    mx=mean(x for _,x,y in tr); my=mean(y for _,x,y in tr)
    var=sum((x-mx)**2 for _,x,y in tr)
    if var<=1e-10: return {},[]
    beta=sum((x-mx)*(y-my) for _,x,y in tr)/var
    intercept=my-beta*mx
    weight=min((0,.25,.5,.75,1.),key=lambda w:(mean(abs((1-w)*x+w*(intercept+beta*x)-y) for _,x,y in va),w))
    m=dict(intercept=intercept,beta=beta,ar_weight=weight,train_end="2024-03-31",
           validation_end="2024-04-30",test_end="2024-05-31",n_train=len(tr),n_validation=len(va),n_test=len(te))
    p=[]
    for d,x,y in te:
        ar=intercept+beta*x
        for name,v in (("persistence",x),("self_ar",ar),("ar_blend",(1-weight)*x+weight*ar)):
            p.append(dict(date=d,concept="water_temperature",model=name,actual=y,previous=x,prediction=v))
    return m,p
