// IdeaGen delivery pipeline (guide 8.2): runs after merge to main (SCM polling) and nightly.
// GitHub Actions guards pull requests; Jenkins builds, ships and checks what was merged.
// Any failure stops the pipeline. A failure after Deploy rolls the changed deployments back.
pipeline {
  agent any
  options {
    timestamps()
    disableConcurrentBuilds()
    buildDiscarder(logRotator(numToKeepStr: '30'))
    timeout(time: 60, unit: 'MINUTES')  // cold builds (no layer cache, UI npm ci) take ~40 min
  }
  environment {
    REGISTRY = 'localhost:5050'                 // host Docker daemon pushes here
    REGISTRY_IN_CLUSTER = 'ideagen-registry:5050' // the cluster pulls from here
    BASE_URL = 'http://k3d-ideagen-serverlb/api'  // Ingress, reached over the k3d network
  }
  stages {
    stage('Checkout') {
      steps {
        script {
          env.TAG = sh(returnStdout: true, script: 'git rev-parse --short=7 HEAD').trim()
          env.DEPLOYED = 'false'
        }
        echo "Building ${env.TAG}"
      }
    }
    stage('Build') { steps { sh './scripts/build_images.sh $TAG' } }
    stage('Push')  { steps { sh './scripts/push_images.sh $TAG' } }
    stage('Deploy') {
      steps {
        script { env.DEPLOYED = 'true' }
        sh './scripts/deploy.sh $TAG'
      }
    }
    stage('Smoke') { steps { sh 'python3 scripts/smoke_test.py' } }
    stage('Eval') {
      when { triggeredBy 'TimerTrigger' }
      steps { sh './scripts/check_eval.sh' }
    }
  }
  post {
    failure {
      script {
        if (env.DEPLOYED == 'true') {
          echo 'Deploy or smoke test failed: rolling back'
          sh './scripts/rollback.sh'
        } else {
          echo 'Pipeline failed before deploy: nothing promoted'
        }
      }
    }
    success {
      echo "Deployed ${env.TAG}"
      // Housekeeping: drop old image tags, unused node images and stale build cache so Docker's
      // disk stops growing with every build. Keeps what runs, the last 3 commits and the registry.
      sh './scripts/cleanup_images.sh || true'
    }
  }
}
