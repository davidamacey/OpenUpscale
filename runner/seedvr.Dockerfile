# syntax=docker/dockerfile:1
# The model runner with SeedVR2: ComfyUI's code for it, in a Python environment of its own, since the runner is
# held on CUDA 12 and ComfyUI wants 13. Built by scripts/build_runner.sh after the runner.
ARG RUNNER_IMAGE=openupscale-runner:local
FROM scratch AS comfyui
# v0.50.0. ComfyUI is GPL-3.0; the model code in it comes from ByteDance's SeedVR, Apache-2.0.
ADD https://github.com/Comfy-Org/ComfyUI.git#908b255d84823bcd8449ce149bdd1ef3706a6490 /

FROM ${RUNNER_IMAGE}
USER root
COPY seedvr-requirements.txt /tmp/requirements.txt
RUN --mount=type=bind,from=wheels,target=/wheels \
    /usr/bin/python3 -m venv --without-pip /opt/seedvr \
    && pip --python /opt/seedvr/bin/python install --no-cache-dir --no-index --no-deps --no-compile \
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
