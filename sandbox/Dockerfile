# Sandbox image for SANDBOX_PROVIDER=local_docker: one privileged Docker-in-Docker container per attempt.
# Student projects are built and started by the nested daemon, never by the host daemon.
#   - git and curl are baked in, so a new sandbox does not download them on every start;
#   - the nested daemon pulls Docker Hub images through mirror.gcr.io (no anonymous Docker Hub rate limit),
#     falling back to Docker Hub for images the mirror does not hold.
FROM mirror.gcr.io/library/docker:27.5.1-dind@sha256:aa3df78ecf320f5fafdce71c659f1629e96e9de0968305fe1de670e0ca9176ce
RUN apk add --no-cache git curl
COPY daemon.json /etc/docker/daemon.json
