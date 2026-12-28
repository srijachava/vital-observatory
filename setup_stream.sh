set -eu
mkdir -p .venv/kafka .venv/connectors
.venv/bin/python -m pip install -r requirements.txt
cd .venv
file=kafka_2.13-4.1.2.tgz
curl -fsSL "https://downloads.apache.org/kafka/4.1.2/$file" -o "$file"
curl -fsSL "https://downloads.apache.org/kafka/4.1.2/$file.sha512" -o "$file.sha512"
expected=$(sed 's/.*://' "$file.sha512" | tr -d '[:space:]' | tr A-F a-f)
test "$(shasum -a 512 "$file" | cut -d' ' -f1)" = "$expected"
tar -xzf "$file" -C kafka --strip-components 1
cd connectors
for artifact in spark-sql-kafka-0-10_2.13 spark-token-provider-kafka-0-10_2.13; do
 curl -fsSLO "https://repo.maven.apache.org/maven2/org/apache/spark/$artifact/4.0.1/$artifact-4.0.1.jar"
done
curl -fsSLO https://repo.maven.apache.org/maven2/org/apache/commons/commons-pool2/2.12.0/commons-pool2-2.12.0.jar
curl -fsSLO https://repo.maven.apache.org/maven2/org/apache/kafka/kafka-clients/3.9.1/kafka-clients-3.9.1.jar
