# Runs the tests of generated code. It holds Python and pytest, and nothing of ours.
FROM python:3.14-slim@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76
COPY requirements.txt /requirements.txt
RUN pip install --no-cache-dir --no-deps --only-binary=:all: --require-hashes -r /requirements.txt
USER 65534:65534
