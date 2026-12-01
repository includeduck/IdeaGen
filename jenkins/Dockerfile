# Jenkins for IdeaGen delivery (guide 8.2). Local only: it drives the host Docker daemon and the
# k3d cluster. Build + run: see jenkins/README.md.
FROM jenkins/jenkins:2.580.3-lts-jdk21
USER root
ARG KUBECTL_VERSION=v1.37.3
RUN apt-get update \
 && apt-get install -y --no-install-recommends docker-cli curl ca-certificates python3 \
 && rm -rf /var/lib/apt/lists/* \
 && curl -fsSL -o /usr/local/bin/kubectl "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl" \
 && chmod +x /usr/local/bin/kubectl
USER jenkins
ENV JAVA_OPTS="-Djenkins.install.runSetupWizard=false" \
    CASC_JENKINS_CONFIG=/var/jenkins_home/casc.yaml
COPY plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt
COPY casc.yaml /usr/share/jenkins/ref/casc.yaml
