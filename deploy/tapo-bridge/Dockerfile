# Tapo bridge: recent pytapo (TPAP login) for LufiHome's camera alarm, issue #23.
# Some of pytapo's dependencies have no wheel for the Pi and are compiled in a
# build stage; the final image has no compiler.
ARG PYTAPO=3.4.43

FROM python:3.12-slim AS build
ARG PYTAPO
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev libffi-dev \
    && rm -rf /var/lib/apt/lists/*
RUN pip wheel --no-cache-dir --wheel-dir /wheels pytapo==$PYTAPO

FROM python:3.12-slim
ARG PYTAPO
COPY --from=build /wheels /wheels
RUN pip install --no-cache-dir --no-index --find-links /wheels pytapo==$PYTAPO && rm -rf /wheels
WORKDIR /app
COPY tapo_bridge.py .
USER nobody
CMD ["python", "-u", "tapo_bridge.py"]
