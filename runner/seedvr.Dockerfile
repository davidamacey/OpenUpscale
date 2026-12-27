# syntax=docker/dockerfile:1
# The model runner with SeedVR2: ComfyUI's code for it, in a Python environment of its own, since the runner is
# held on CUDA 12 and ComfyUI wants 13. Built by scripts/build_runner.sh after the runner.
ARG RUNNER_IMAGE=openupscale-runner:local
FROM scratch AS comfyui
# v0.50.0. ComfyUI is GPL-3.0; the model code in it comes from ByteDance's SeedVR, Apache-2.0.
ADD https://github.com/Comfy-Org/ComfyUI.git#908b255d84823bcd8449ce149bdd1ef3706a6490 /

# For the build only: the runner's images have no pip, whose bundled libraries have known vulnerabilities.
FROM scratch AS pip
ADD --checksum=sha256:5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb \
    https://files.pythonhosted.org/packages/81/58/267b69da183283de67d6f1567dca30b7725f556a5a96451a096e426097e4/pip-26.3.1-py3-none-any.whl /pip.whl

FROM ${RUNNER_IMAGE}
USER root
COPY seedvr-requirements.txt /tmp/requirements.txt
RUN --mount=type=bind,from=wheels,target=/wheels --mount=type=bind,from=pip,target=/pip \
    /usr/bin/python3 -m venv --without-pip /opt/seedvr \
    && /opt/seedvr/bin/python /pip/pip.whl/pip install --no-cache-dir --no-index --no-deps --no-compile \
        --find-links=/wheels -r /tmp/requirements.txt
# Only what the model code imports: no server, no interface, no other nodes.
COPY --from=comfyui LICENSE folder_paths.py node_helpers.py protocol.py /opt/comfyui/
COPY --from=comfyui comfy /opt/comfyui/comfy
COPY --from=comfyui comfy_api /opt/comfyui/comfy_api
COPY --from=comfyui comfy_execution /opt/comfyui/comfy_execution
COPY --from=comfyui comfy_extras/nodes_seedvr.py /opt/comfyui/comfy_extras/
RUN env -u LD_LIBRARY_PATH PYTHONPATH=/opt/comfyui /opt/seedvr/bin/python -c \
    "from comfy.cli_args import args; args.cpu = True; import comfy.sd, comfy.sample, comfy_extras.nodes_seedvr"
USER 1000:1000
