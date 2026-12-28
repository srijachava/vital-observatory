#!/bin/bash
set -eu
export JAVA_HOME="$PWD/.venv/jdk21/Contents/Home"
export PATH="$JAVA_HOME/bin:$PWD/.venv/kafka/bin:$PATH"
mkdir -p outputs/kafka
conf="$PWD/outputs/kafka/server.properties"
cat > "$conf" <<EOF
process.roles=broker,controller
node.id=1
controller.quorum.bootstrap.servers=127.0.0.1:19093
listeners=PLAINTEXT://127.0.0.1:19092,CONTROLLER://127.0.0.1:19093
advertised.listeners=PLAINTEXT://127.0.0.1:19092
controller.listener.names=CONTROLLER
listener.security.protocol.map=CONTROLLER:PLAINTEXT,PLAINTEXT:PLAINTEXT
log.dirs=$PWD/outputs/kafka/store
offsets.topic.replication.factor=1
transaction.state.log.replication.factor=1
transaction.state.log.min.isr=1
num.partitions=1
EOF
if [ ! -f outputs/kafka/store/meta.properties ]; then
 kafka-storage.sh format --standalone -t "$(kafka-storage.sh random-uuid)" -c "$conf"
fi
exec kafka-server-start.sh "$conf"
