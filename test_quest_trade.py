from copy import deepcopy
from time import time
import json

import pytest
from fastapi import HTTPException

import community, domain, engine, experience, goods, life, server, store
from test_engine import BASE


@pytest.fixture
def port(monkeypatch):
    monkeypatch.setattr(server,"providers",{},raising=False)
    d=store.founding()
    community.initialize(d)
    life.initialize(d)
    mira,rowan,other=d['npcs'].values()
    ink=goods.definition({'name':'Bottle of Ink'})
    d['world']['objects'].append(ink)
    rowan['inventory'][ink['id']]=1
    return d,rowan,mira,ink['id']


def test_visible_named_gift_and_record(port):
    d,r,m,k=port
    s=domain.create_session(d,dict(npcs=[r['id'],m['id']]),True)
    p,w,people,items,session,_=server.inputs(d,s,r['id'])
    ctx,_,_=engine._projection(p,w,people,items,session)
    assert {'name':'Bottle of Ink','quantity':1,'id':k} in ctx['self']['inventory_named']
    op,body=w['options']['Give 1 Bottle of Ink to Mira Vale']
    assert op=='item' and body['op']=='give_stack'
    outcome=life.journal(d,r,body)
    tx=next(iter(d['transactions'].values()))
    assert tx['item']==k and tx['target']==m['id'] and tx['operation']=='give_stack'
    assert k not in r['inventory'] and m['inventory'][k]==1
    assert '1 Bottle of Ink' in outcome['message']
    assert '1 Bottle of Ink' in m['feedback'][-1]['text']
    assert 'Rowan Flint' in m['feedback'][-1]['text']
    assert not m['memories']
    with pytest.raises(HTTPException):
        goods.act(d,r,body)


@pytest.mark.parametrize("reason",["gone","asleep","sold","locked","full","self","unique"])
def test_stale_transfer_is_atomic(port,reason):
    d,r,m,k=port
    b=goods.options(d,r)['Give 1 Bottle of Ink to Mira Vale']
    if reason=='gone':m['location']='elsewhere'
    if reason=='asleep':m['condition']['state']='sleeping'
    if reason=='sold':del r['inventory'][k]
    if reason=='locked':d['world']['objects'][-1]['tradeable']=False
    if reason=='full':m['inventory'][k]=10**9
    if reason=='self':b['target']=r['id']
    if reason=='unique':d['world']['objects'][-1]['unique']=True
    snap=deepcopy(d)
    with pytest.raises(HTTPException):
        life.journal(d,r,b)
    assert d==snap


def test_receipt_evidence(port):
    d,r,m,k=port
    s=domain.create_session(d,dict(npcs=[r['id'],m['id']]),True)
    offer=domain.trade(d,s,r['id'],dict(operation='offer',target=m['id'],give={k:1}))['offer']
    assert k not in m['inventory']
    outcome=domain.apply(d,s,m['id'],dict(speech='',action='',leave=False,trade=dict(operation='accept',offer_id=offer['id'])))
    row=dict(operation='stay',outcome=outcome,location='',failed=False,item_op='')
    facts=experience.evidence(d,m,s,row,[])
    assert 'Received 1 Bottle of Ink from Rowan Flint' in facts['result']['text']
    assert 'Gave 1 Bottle of Ink to Mira Vale' in r['feedback'][-1]['text']
    assert k not in r['inventory'] and m['inventory'][k]==1
    assert not m['memories'] and not r['memories']


def test_player_and_ambient_rotating_menu(port,monkeypatch):
    d,r,m,k=port
    d['users']['trix']=dict(name='Trix',id='trix',inventory={},location='')
    monkeypatch.setitem(community.seen,'trix',time())
    for i in range(25):
        goods.create(d,dict(type=k,holder='place:',title='Prop '+str(i)))
    s=domain.create_session(d,dict(npcs=[r['id'],m['id']]),True)
    s.update(active=[r['id']],ambient=True,public=True)
    r['object_cursor']=35
    _,world,*_=server.inputs(d,s,r['id'])
    actions=world['options']
    assert 'Give 1 Bottle of Ink to Mira Vale' in actions
    assert any(label.startswith('Inspect Prop') for label in actions)
    b=goods.options(d,r)['Give 1 Bottle of Ink to Trix']
    goods.act(d,r,b)
    assert d['users']['trix']['inventory']=={k:1}


def test_unique_consumable_protected(port):
    d,r,m,k=port
    relic=goods.definition(dict(name='Sacred apple',unique=True,consumable=True))
    d['world']['objects'].append(relic)
    item=goods.create(d,dict(type=relic['id'],holder='person:'+r['id']))
    for op in ('withdraw','use'):
        with pytest.raises(HTTPException):
            goods.act(d,r,dict(op=op,id=item['id']))
    assert item['id'] in d['items']


def test_incomplete_offer_rejected():
    schema=engine._schema(['mira'],[],['ink'])
    response=dict(BASE,operation='offer',target='',give=[],want=[],offer_id='')
    with pytest.raises(ValueError,match='target'):
        engine._decision(json.dumps(response),schema,[])


def test_receipt_private_provenance(port):
    d,r,m,k=port
    m["private"]=True
    goods.act(d,r,dict(op='give_stack',id=k,target=m['id']))
    row=dict(operation='stay',outcome="Stayed in place",location='',failed=False,item_op='')
    s=dict(active=[r['id'],m['id']])
    facts=experience.evidence(d,m,s,row,[])
    assert 'Received 1 Bottle of Ink from Rowan Flint' in facts['receipt']['text']
    assert 'receipt' not in experience.evidence(d,m,dict(s,public=True),row,[])
    assert 'receipt' not in experience.evidence(d,m,dict(s,players=['other']),row,[])


def test_quest_offer_schema(port,monkeypatch):
    import asyncio
    d,r,m,k=port
    r["physical"]={"quest_journal":[]}
    moves={"Offer quest to Mira Vale":("quest_offer",m["id"])}
    async def generate(actor,providers,context,schema,system,partial,log,transport):
        assert "writing" in schema["required"]
        assert "Quest offers are optional" in system
        assert "JSON array" in system
        label=next(iter(moves))
        payload=dict(BASE,plan="",choice=label,writing='[{"kind":"visit","target":"Harbour"}]')
        log['response']=json.dumps(payload)
    monkeypatch.setattr(engine,'_generate',generate)
    choice=asyncio.run(engine.decide(r,dict(options=moves),[r,m],[],{}, {},lambda _:None,{}))
    assert json.loads(choice['writing'])[0]['target']=='Harbour'


def test_stale_offer_blocks_trade_after_move(port):
    d,r,m,k=port
    s=domain.create_session(d,dict(npcs=[r['id'],m['id']]),True)
    offer=domain.trade(d,s,r['id'],dict(operation='offer',target=m['id'],give={k:1}))['offer']
    m['location']='library'
    with pytest.raises(HTTPException):
        domain.trade(d,s,m['id'],dict(operation='accept',offer_id=offer['id']))
    assert r['inventory'][k]==1 and k not in m['inventory']
