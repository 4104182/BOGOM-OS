# SPDX-License-Identifier: AGPL-3.0-only
"""История поиска и проверки способов вывода на виртуальных механизмах."""
from contextlib import closing
import json

from experiment_memory import encode
from inquiry_memory import Inquiries
from plan_evidence import digest
from portable_policy import require
from reasoning_bench import (CHANGE,MONITOR_SIZE,TRIAL_SIZE,assess,candidates,propose)
from reasoning_search import infer
from transfer_library import Transfer


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")

VERSION='bogom.reasoning/1'
BODIES=('hand','parallel','tendon')
PENDING=('frozen','tested','qualified')
BATCHES=(TRIAL_SIZE,TRIAL_SIZE,MONITOR_SIZE)


def advance_state(book,old,allowed,*,version=2):
    if old is None:
        plan=propose(book,allowed,version=version)
        pending=candidates(plan)
        return dict(body=book.body,archive=book.key,plan=plan,rounds=[],active={},
                    eligible=pending,stage='frozen' if pending else 'unresolved',
                    spent=0,command_ready=False)
    require(old['stage'] in PENDING and old['archive']==book.key,'inactive experiment')
    number=len(old['rounds'])
    count=BATCHES[number]
    # Разные объекты при поиске, двух экзаменах и первом применении.
    start=37140000+1000*BODIES.index(book.body)+number*100
    used={k for r in old['rounds'] for k in r['keys']}
    tested=old['eligible']
    report=assess(book,old['plan'],tested,start,count,used,allowed)
    passing={k:m for k,m in tested.items() if report['test'].get(k,{}).get('passed')}
    stage=('tested','qualified','adopted')[number]
    if not passing:
        stage='rejected' if report['trusted'] else 'untrusted'
    return dict(old,rounds=old['rounds']+[report],eligible=passing,
                active=passing if stage=='adopted' else {},stage=stage,
                spent=old['spent']+report['spent'])


def revise(old,report):
    require(old and old['active'],'no active methods')
    # Маленькая группа годится для поиска явного опровержения, а не для сравнения средних.
    retained={k:m for k,m in old['active'].items() if report['trusted'] and
              k in report['test'] and report['test'][k]['after']['misses']==0}
    return dict(old,stage='adopted' if retained else 'suspended',active=retained,
                eligible=retained,spent=old['spent']+report['spent'])


def stamp(state):
    return digest([state['archive'],state['active']])


class Reasoning:
    """События в собственной таблице резервируемого журнала. Старые навыки не переписываем."""
    def __init__(self,folder):
        self.journal=Transfer(folder)
        self.folder=self.journal.path.parent
        with closing(self.journal.connect()) as db:
            db.execute('CREATE TABLE IF NOT EXISTS methods('
                       'id INTEGER PRIMARY KEY,parent TEXT,kind TEXT,body TEXT,'
                       'payload TEXT,checksum TEXT)')

    def history(self,replay=False):
        head=(0,VERSION)
        states={}
        books={}
        used=set()
        with closing(self.journal.connect()) as db:
            for index,parent,kind,body,payload,key in db.execute('SELECT * FROM methods ORDER BY id'):
                require((index-1,parent)==head and len(payload)<=500000 and body in BODIES
                        and digest([index,parent,kind,body,payload])==key,'damaged reasoning journal')
                item=json.loads(payload, parse_constant=_reject_json_constant)
                state=item['state']
                require(state['body']==body and state['command_ready'] is False,'invalid method')
                last=states.get(body)
                if kind=='step':
                    if state['rounds']:
                        used.update(state['rounds'][-1]['keys'])
                elif kind=='check':
                    keys=item['report']['keys']
                    require(not used.intersection(keys),'reused feedback')
                    used.update(keys)
                else:
                    require(kind=='undo','unknown method event')
                if replay:
                    if body not in books:
                        books[body]=Inquiries(self.folder).knowledge(body)
                    book=books[body]
                    require(state['archive']==book.key,'changed archive')
                    if kind=='step':
                        version=state['plan'].get('search_version',1)
                        expected=dict(state=advance_state(book,last,lambda:True,version=version))
                    elif kind=='check':
                        report=assess(book,last['plan'],last['active'],item['seed'],item['count'])
                        expected=dict(state=revise(last,report),report=report,seed=item['seed'],count=item['count'])
                    else:
                        require(last and last['active'],'nothing to withdraw')
                        expected=dict(state=dict(last,active={},eligible={},stage='withdrawn'))
                    require(payload==encode(expected),'inconsistent method history')
                states[body]=state
                head=(index,key)
        return head,states,used

    def audit(self):
        return self.history(True)[1]

    def _save(self,head,kind,record,allowed):
        state=record['state']
        index,parent=head
        payload=encode(record)
        require(len(payload)<=500000,'method record limit')
        event=[index+1,parent,kind,state['body'],payload]
        with closing(self.journal.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            actual=db.execute('SELECT id,checksum FROM methods ORDER BY id DESC LIMIT 1').fetchone()
            if (actual or (0,VERSION))!=head or not allowed():
                return False
            db.execute('INSERT INTO methods VALUES(?,?,?,?,?,?)',(*event,digest(event)))
        return True

    def step(self,allowed=lambda:True):
        if not allowed():
            return False
        head,states,_=self.history()
        for body in BODIES:
            old=states.get(body)
            if old and old['stage'] not in PENDING:
                continue
            book=Inquiries(self.folder).knowledge(body)
            if not all(row['signals'] for row in book.pilot):
                continue
            try:
                state=advance_state(book,old,allowed)
            except InterruptedError:
                if allowed():
                    raise
                return False
            return self._save(head,'step',dict(state=state),allowed)
        return False

    def undo(self,body):
        head,states,_=self.history()
        state=states.get(body)
        if not state or not state['active']:
            return False
        return self._save(head,'undo',dict(state=dict(state,stage='withdrawn',
                           active={},eligible={})),lambda:True)

    def predict(self,book,fields,read,*,budget=8):
        """Только предварительное суждение на виртуальных данных в данной калибровке."""
        head,states,_=self.history()
        state=states.get(book.body)
        require(type(budget) is int and 0<=budget<=32,'invalid prediction budget')
        require(type(fields) in (tuple,list) and all(type(k) is str for k in fields),'invalid fields')
        if (not state or state['archive']!=book.key or not fields
                or not set(fields)<=state['active'].keys()):
            return dict(status='unavailable',command_ready=False)
        methods={k:state['active'][k] for k in fields}
        result=infer(methods,read,budget)
        if head!=self.history()[0]:
            return dict(status='superseded',command_ready=False)
        return dict(result,method=stamp(state),state='not_inferred',validity='sample',
                    body=book.body,archive=book.key)

    def check(self,book,seed,count,allowed=lambda:True):
        """Повторное применение на копиях. Ошибка отзывает только затронутый прогноз."""
        require(type(seed) is int and 10**9<=seed<2**53 and type(count) is int
                and 1<=count<=32,'invalid check')
        head,states,used=self.history()
        old=states.get(book.body)
        if not old or old['archive']!=book.key or not old['active'] or not allowed():
            return None
        from contact_transfer import geometry_key
        from inquiry_fixture import ContactCell
        if any(digest(geometry_key(ContactCell(book.body,k,'check'+str(k)).station)) in used
               for k in range(seed,seed+count)):
            return None
        try:
            report=assess(book,old['plan'],old['active'],seed,count,used,allowed)
        except InterruptedError:
            if allowed():
                raise
            return None
        updated=revise(old,report)
        item=dict(state=updated,report=report,seed=seed,count=count)
        if not self._save(head,'check',item,allowed):
            return None
        return dict(retained=sorted(updated['active']),method=stamp(old),checked=report,command_ready=False)
