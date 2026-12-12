"""Offline contract for the dispatch replay; schema plus independent replay checks."""
from sim import ROOT, require
import json


def check(obj):
    schema=json.loads((ROOT/'replay/schema.json').read_text())
    def validate(x,spec):
        if '$ref' in spec: return validate(x,schema['$defs'][spec['$ref'].split('/')[-1]])
        if 'const' in spec:require(x==spec['const'],'constant')
        if 'enum' in spec:require(x in spec['enum'],'enum')
        if 'oneOf' in spec:
            matches=0
            for branch in spec['oneOf']:
                try:validate(x,branch)
                except ValueError:continue
                matches+=1
            require(matches==1,'union');return
        kind=spec.get('type')
        if kind is not None:
            require(type(x) in {'null':(type(None),),'object':(dict,), 'array':(list,), 'number':(float,int),'integer':(int,), 'string':(str,)}[kind],'type '+kind)
        if isinstance(x,dict):
            for k in spec.get('required',[]):require(k in x,'missing '+k)
            for k,v in spec.get('properties',{}).items():
                if k in x:validate(x[k],v)
        if isinstance(x,list):
            require(spec.get('minItems',0)<=len(x)<=spec.get('maxItems',len(x)),'array length')
            for item in x:validate(item,spec.get('items',{}))
    validate(obj,schema)


def definition():
    def ref(n):return {'$ref':'#/$defs/'+n}
    def obj(**p):return dict(type='object',properties=p,required=list(p))
    def arr(s,**kw):return dict(type='array',items=s,**kw)
    number={'type':'number'};integer={'type':'integer'};ids=arr(integer);xy=arr(number,minItems=2,maxItems=2)
    plan=arr(arr(ids,minItems=1),minItems=1)
    action=lambda k,**args:obj(kind={'const':k},start=number,end=number,**args)
    events=arr(arr(ref('event')))
    spec=obj(fleet=integer,capacity=integer,close=number,reload=number,depot=integer)
    decision=dict(plan=plan,accepted=ids,rejected=ids,disrupted=ids,latency_ms=number)
    defs=dict(job=obj(id=integer,xy=xy,release=number,open=number,due=number,demand=integer,service=number),
              event={'oneOf':[action('load',manifest=ids),action('travel',origin=integer,dest=integer,distance=number),
                              action('service',id=integer,arrival=number),action('unload')]},
              truck=obj(id=integer,node=integer,xy=xy,ready=number,available=number,onboard=ids,load=integer,
                        lock={'oneOf':[{'type':'null'},ref('event')]}),
              frame=obj(**decision,time=number,trucks=arr(ref('truck')),previous=plan,arrivals=arr(ref('job')),
                        cancel_requested=ids,canceled=ids,canceled_to_date=ids,completed=ids,schedule=events))
    result=obj(version={'const':'tourmill.dispatch.v1'},day={'type':'string'},seed=integer,
               units=obj(time={'const':'minutes'},distance={'const':'distance units'},speed={'const':1},latency={'const':'ms'}),
               initial=obj(spec=spec,requests=arr(ref('job')),plan=plan),frames=arr(ref('frame'),minItems=1),
               decisions=arr(obj(**decision)),executed=events,completed_ids=ids,
               stats=obj(distance=number,**{k:integer for k in 'requests_offered accepted rejected completed canceled_after_accept initial_completed initial_canceled disrupted_stops active_vehicles'.split()}))
    return {'$schema':'https://json-schema.org/draft/2020-12/schema','$defs':defs,**result}

if __name__=='__main__':
    path=ROOT/'replay/schema.json';path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(definition(),indent=2)+'\n')
