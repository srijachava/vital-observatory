import os
from pathlib import Path
from tempfile import TemporaryDirectory
import pandas as pd
from pyspark.sql import SparkSession, Window, functions as F
from detector import KEY, VITALS, run


def extract(path):
    os.environ['JAVA_HOME'] = str(Path(".venv/jdk21/Contents/Home").resolve()) if Path(".venv/jdk21").exists() else os.environ["JAVA_HOME"]
    os.environ['SPARK_LOCAL_IP'] = '127.0.0.1'
    spark = (SparkSession.builder.master('local[2]').appName('VitalDB')
             .config('spark.ui.enabled','false').config('spark.sql.shuffle.partitions','4')
             .getOrCreate())
    try:
        df = spark.read.csv(path, header=True, inferSchema=True)
        w = Window.partitionBy('caseid').orderBy('time_index')
        roll = w.rangeBetween(-5,0)
        derived = [(F.col(c)-F.lag(c).over(w)).alias(c+'_rate') for c in VITALS]
        derived += [F.avg(c).over(roll).alias(c+'_avg') for c in VITALS]
        derived += [F.stddev_samp(c).over(roll).alias(c+'_std') for c in VITALS]
        with TemporaryDirectory() as folder:
            dest = Path(folder)/'features'
            df.select(*KEY,*VITALS,*derived).fillna(0).write.csv(str(dest),header=True)
            return pd.concat([pd.read_csv(f) for f in dest.glob('part*.csv')],ignore_index=True)
    finally:
        spark.stop()


if __name__ == '__main__':
    frame = extract('Small_data.csv')
    run(frame, Path('outputs/spark'), prepared=True)
