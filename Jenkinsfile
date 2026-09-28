// oracle-db-ddl-sync: gpu-db icin DDL export + push job.
// Eski Jenkinsfile'daki SSH+remote-script yaklasimini degistirir:
// artik Oracle'a network uzerinden dogrudan baglanip DBMS_METADATA.GET_DDL
// cagiran bir Python paketi calisir; sonuc gpu-db checkout'una yazilir ve
// (credential'lar tanimliysa) push edilir.

pipeline {
    agent any

    options {
        disableConcurrentBuilds()
    }

    environment {
        GIT_REPO_NAME = "gpu-db"
        GIT_BRANCH = "master"
        GIT_REPO_URL = "https://tlcbitbucket.innova.com.tr/scm/skyrsm/gpu-db.git"

        BITBUCKET_CREDENTIAL_ID = "gpu-db-http-mkaracan"
        ORACLE_CREDENTIAL_ID = "<ORACLE_DB_CREDENTIAL_ID>"
    }

    triggers {
        cron('20 7,19 * * *')
    }

    stages {
        stage('Checkout gpu-db master') {
            steps {
                dir('gpu-db') {
                    git branch: "${env.GIT_BRANCH}",
                        credentialsId: "${env.BITBUCKET_CREDENTIAL_ID}",
                        url: "${env.GIT_REPO_URL}"
                }
            }
        }

        stage('Checkout oracle-db-ddl-sync') {
            steps {
                dir('oracle-db-ddl-sync') {
                    checkout scm
                }
            }
        }

        stage('Prepare runtime') {
            steps {
                dir('oracle-db-ddl-sync') {
                    sh '''
                        set -eu
                        python3 -m venv .venv
                        .venv/bin/pip install -q -e .
                    '''
                }
            }
        }

        stage('Extract DDL and push') {
            steps {
                withCredentials([
                    usernamePassword(
                        credentialsId: "${env.ORACLE_CREDENTIAL_ID}",
                        usernameVariable: 'ORACLE_USER',
                        passwordVariable: 'ORACLE_PASSWORD'
                    ),
                    string(
                        credentialsId: '<ORACLE_DSN_CREDENTIAL_ID>',
                        variable: 'ORACLE_DSN'
                    ),
                    usernamePassword(
                        credentialsId: "${env.BITBUCKET_CREDENTIAL_ID}",
                        usernameVariable: 'GIT_USERNAME',
                        passwordVariable: 'GIT_PASSWORD'
                    )
                ]) {
                    sh '''
                        set +x
                        set -eu
                        export GIT_REPO_URL="${GIT_REPO_URL}"
                        oracle-db-ddl-sync/.venv/bin/oracle-db-ddl-sync \
                            --config oracle-db-ddl-sync/config/example.toml \
                            --repo-root gpu-db
                    '''
                }
            }
        }
    }

    post {
        always {
            archiveArtifacts artifacts: 'gpu-db/**/*.sql', allowEmptyArchive: true
        }
    }
}
