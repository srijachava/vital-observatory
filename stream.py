import argparse
import os
import time
import uuid
import json
import hashlib
from pathlib import Path
import joblib
import pandas as pd
import numpy as np
from detector import KEY,VITALS,combine
from incremental import score, MODEL

BROKER = '127.0.0.1:19092'
TOPIC = 'patient-data-topic'
LIVE = Path('outputs/live')


def produce(args):
    from kafka import KafkaProducer
    model = joblib.load(MODEL)
    data = pd.read_csv(args.csv)[KEY+VITALS].sort_values(KEY)
    if not args.all_patients:
        data = data[data.caseid.isin(model['test'])]
    if args.case is not None:
        data = data[data.caseid==args.case]
    if data.empty:
        raise ValueError('Choose a held-out case')
    producer = KafkaProducer(bootstrap_servers=BROKER,acks='all')
    replay = uuid.uuid4().hex
    print('Replay',replay,flush=True)
    try:
        cases = [case.head(args.limit) if args.limit else case for _,case in data.groupby('caseid')]
        for i in range(0,max(map(len,cases)),10):
            start = time.monotonic()
            for case in cases:
                if i >= len(case):
                    continue
                cid = int(case.caseid.iloc[0])
                msg = dict(replay=replay,rows=case.iloc[i:i+10].to_dict('records'),
                           end=i+10>=len(case),all_patients=args.all_patients)
                producer.send(TOPIC,key=str(cid).encode(),value=json.dumps(msg,allow_nan=False).encode()).get(timeout=30)
            if args.interval:
                time.sleep(max(0,args.interval-(time.monotonic()-start)))
        producer.flush()
    finally:
        producer.close()


def ingest(state, path, incoming, end, allow_training=False):
    old = pd.read_parquet(path) if path.exists() else pd.DataFrame()
    new = incoming[KEY+VITALS].sort_values('time_index')
    if len(old):
        new = new[new.time_index>old.time_index.iloc[-1]]
    if new.empty:
        return
    if not np.array_equal(new.time_index,np.arange(len(old),len(old)+len(new))):
        raise ValueError('Replay must be contiguous from second zero')
    if not np.isfinite(new.values).all() or (new.caseid.iloc[0] in state['trained'] and not allow_training):
        raise ValueError('Invalid or training case')
    prefix = old.tail(5)[KEY+VITALS] if len(old) else new.head(0)
    a,b = score(state,pd.concat([prefix,new],ignore_index=True),len(prefix))
    new = new.assign(forest_score=a,svm_score=b)
    frame = pd.concat([old,new],ignore_index=True)
    # Revisit the previous 99 decisions with 99 extra rows of left context.
    tail = frame.iloc[max(0,len(old)-198):]
    decisions = combine(tail.forest_score.to_numpy(),tail.svm_score.to_numpy())
    stable = max(0,len(old)-99)
    offset = stable - (len(frame)-len(tail))
    for key in ['anomaly','pattern','score']:
        frozen = old[key].to_numpy()[:stable] if stable else decisions[key][:0]
        frame[key] = np.concatenate([frozen, decisions[key][offset:]])
    frame['training_replay'] = int(new.caseid.iloc[0]) in state['trained']
    frame['finalized'] = (frame.index<len(frame)-99) | bool(end)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp = path.with_suffix('.tmp')
    frame.to_parquet(tmp,index=False)
    tmp.replace(path)
    print(path.name,len(frame),'rows, flags',int(frame.anomaly.sum()),flush=True)


def consume(once):
    from pyspark.sql import SparkSession,functions as F
    from pyspark.sql.types import StructType,ArrayType
    os.environ['JAVA_HOME']=str(Path('.venv/jdk21/Contents/Home').resolve())
    os.environ['SPARK_LOCAL_IP']='127.0.0.1'
    version = hashlib.sha256(MODEL.read_bytes()).hexdigest()[:12]
    state = joblib.load(MODEL)
    spark = (SparkSession.builder.master('local[2]').appName('VitalDB replay')
             .config('spark.jars',','.join(str(f.resolve()) for f in Path('.venv/connectors').glob('*.jar')))
             .config('spark.ui.enabled','false').getOrCreate())
    schema = StructType()
    for c in KEY+VITALS:
        schema.add(c,'long' if c in KEY else 'double')
    envelope = StructType().add('replay','string').add('end','boolean').add('all_patients','boolean').add('rows',ArrayType(schema))
    source = (spark.readStream.format('kafka').option('kafka.bootstrap.servers',BROKER)
              .option('subscribe',TOPIC).option('startingOffsets','earliest')
              .option('maxOffsetsPerTrigger',500).load())
    records = (source.select(F.from_json(F.col('value').cast('string'),envelope,
                                        {'mode':'FAILFAST'}).alias('m'))
               .select('m.replay','m.end','m.all_patients',F.explode('m.rows').alias('r')).select('replay','end','all_patients','r.*'))

    def process(batch,epoch):
        df = batch.toPandas()
        for (run,cid),part in df.groupby(['replay','caseid'],sort=False):
            directory = LIVE/version/uuid.UUID(run).hex
            ingest(state,directory/f'{int(cid)}.parquet',part,part.end.any(),allow_training=bool(part.all_patients.fillna(False).all()))

    writer = records.writeStream.foreachBatch(process).option('checkpointLocation',
                str(Path('outputs/checkpoints').resolve()/version))
    if once:
        writer = writer.trigger(availableNow=True)
    try:
        writer.start().awaitTermination()
    finally:
        spark.stop()


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('action',choices=['produce','consume'])
    p.add_argument('--all-patients',action='store_true')
    p.add_argument('--once',action='store_true')
    p.add_argument('--case',type=int)
    p.add_argument('--limit',type=int)
    p.add_argument('--interval',type=float,default=1)
    p.add_argument('--csv',default='Small_data.csv')
    args = p.parse_args()
    if args.action=='produce':
        produce(args)
    else:
        consume(args.once)
