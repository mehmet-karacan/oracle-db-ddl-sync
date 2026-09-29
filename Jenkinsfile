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

        BITBUCKET_CREDENTIAL_ID = "gpu-db-http-oracle-ddl-sync"

        ORACLE_DSN_CREDENTIAL_ID = "oracle-ddl-sync-dsn"
        GPU_USER_DB_CREDENTIAL_ID = "oracle-ddl-sync-gpu-user-db"
        INNOVA_ODI_DB_CREDENTIAL_ID = "oracle-ddl-sync-innova-odi-db"

        // Test asamasinda yalniz mkaracan@innova.com.tr'a gider; dogrulama
        // tamamlandiktan sonra gpu-dev@innova.com.tr gibi genis listeye
        // acikca degistirilecek.
        NOTIFY_TO = "mkaracan@innova.com.tr"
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
                    string(
                        credentialsId: "${env.ORACLE_DSN_CREDENTIAL_ID}",
                        variable: 'ORACLE_DSN'
                    ),
                    usernamePassword(
                        credentialsId: "${env.GPU_USER_DB_CREDENTIAL_ID}",
                        usernameVariable: 'GPU_USER_DB_USER',
                        passwordVariable: 'GPU_USER_DB_PASSWORD'
                    ),
                    usernamePassword(
                        credentialsId: "${env.INNOVA_ODI_DB_CREDENTIAL_ID}",
                        usernameVariable: 'INNOVA_ODI_DB_USER',
                        passwordVariable: 'INNOVA_ODI_DB_PASSWORD'
                    ),
                    usernamePassword(
                        credentialsId: "${env.BITBUCKET_CREDENTIAL_ID}",
                        usernameVariable: 'GIT_USERNAME',
                        passwordVariable: 'GIT_PASSWORD'
                    )
                ]) {
                    script {
                        sh '''
                            set +x
                            set -eu
                            printf '%s\\n' "$GIT_USERNAME" > gpu-db/.oracle_ddl_sync_git_user.txt
                        '''

                        env.PIPELINE_RC = sh(
                            returnStatus: true,
                            script: '''
                                set +x
                                set -eu
                                export GIT_REPO_URL="${GIT_REPO_URL}"
                                oracle-db-ddl-sync/.venv/bin/oracle-db-ddl-sync \
                                    --config oracle-db-ddl-sync/config/example.toml \
                                    --repo-root gpu-db
                            '''
                        ).toString()

                        if (env.PIPELINE_RC != '0') {
                            error("oracle-db-ddl-sync basarisiz; exit=${env.PIPELINE_RC}")
                        }
                    }
                }
            }
        }
    }

    post {
        always {
            archiveArtifacts artifacts: 'gpu-db/**/*.sql', allowEmptyArchive: true

            script {

                def buildResult =
                    currentBuild.currentResult ?: 'UNKNOWN'

                def buildDuration =
                    currentBuild.durationString
                        .replace(" and counting", "")

                def commitHash = "-"
                def shortCommitHash = "-"
                def gitUser = "-"
                def pushStatus =
                    "Push asamasina ulasilamadi."

                if (fileExists('gpu-db/.oracle_ddl_sync_git_user.txt')) {
                    gitUser =
                        readFile('gpu-db/.oracle_ddl_sync_git_user.txt').trim()
                }

                if (fileExists('gpu-db/.oracle_ddl_sync_commit.txt')) {
                    commitHash =
                        readFile('gpu-db/.oracle_ddl_sync_commit.txt').trim()

                    if (commitHash) {
                        shortCommitHash =
                            commitHash.length() >= 8
                                ? commitHash.substring(0, 8)
                                : commitHash
                    }
                }

                if (fileExists('gpu-db/.oracle_ddl_sync_push_status.txt')) {

                    def pushResult =
                        readFile('gpu-db/.oracle_ddl_sync_push_status.txt').trim()

                    if (pushResult == 'SUCCESS') {

                        pushStatus =
                            "Degisiklikler Bitbucket'a basariyla gonderildi."

                    } else if (pushResult == 'NO_CHANGE') {

                        pushStatus =
                            "Degisiklik bulunmadi. Push islemi yapilmadi."

                    } else if (pushResult == 'FAILURE') {

                        pushStatus =
                            "Bitbucket push islemi tamamlanamadi."
                    }
                }

                /*
                 * ============================================================
                 * DB DEGISIKLIKLERINI HAZIRLA
                 * ============================================================
                 *
                 * Git:
                 * A = Added
                 * M = Modified
                 * D = Deleted
                 *
                 * Mail:
                 * E = Eklendi
                 * D = Degistirildi
                 * S = Silindi
                 *
                 * Siralama:
                 * E -> D -> S
                 */

                def statusMap = [:]
                def numstatMap = [:]

                def changeDataAvailable =
                    fileExists('gpu-db/.oracle_ddl_sync_status.tsv') &&
                    fileExists('gpu-db/.oracle_ddl_sync_numstat.tsv')

                if (fileExists('gpu-db/.oracle_ddl_sync_status.tsv')) {

                    readFile('gpu-db/.oracle_ddl_sync_status.tsv')
                        .readLines()
                        .findAll {
                            it?.trim()
                        }
                        .each { line ->

                            def parts =
                                line.split('\t', 2)

                            if (parts.size() == 2) {

                                def gitStatus =
                                    parts[0].trim()

                                def filePath =
                                    parts[1].trim()

                                def mailStatus = "D"

                                if (gitStatus.startsWith("A")) {

                                    mailStatus = "E"

                                } else if (
                                    gitStatus.startsWith("D")
                                ) {

                                    mailStatus = "S"
                                }

                                statusMap[filePath] =
                                    mailStatus
                            }
                        }
                }

                if (fileExists('gpu-db/.oracle_ddl_sync_numstat.tsv')) {

                    readFile('gpu-db/.oracle_ddl_sync_numstat.tsv')
                        .readLines()
                        .findAll {
                            it?.trim()
                        }
                        .each { line ->

                            def parts =
                                line.split('\t', 3)

                            if (parts.size() == 3) {

                                def addedText =
                                    parts[0].trim()

                                def deletedText =
                                    parts[1].trim()

                                def filePath =
                                    parts[2].trim()

                                def added =
                                    (addedText ==~ /^[0-9]+$/)
                                        ? addedText.toInteger()
                                        : 0

                                def deleted =
                                    (deletedText ==~ /^[0-9]+$/)
                                        ? deletedText.toInteger()
                                        : 0

                                numstatMap[filePath] = [
                                    added: added,
                                    deleted: deleted
                                ]
                            }
                        }
                }

                def changes = []

                statusMap.each {
                    filePath,
                    mailStatus ->

                    def stats =
                        numstatMap[filePath] ?: [
                            added: 0,
                            deleted: 0
                        ]

                    changes << [
                        status: mailStatus,
                        path: filePath,
                        added: stats.added,
                        deleted: stats.deleted
                    ]
                }

                def statusPriority = [
                    "E": 1,
                    "D": 2,
                    "S": 3
                ]

                changes.sort { a, b ->

                    def priorityCompare =
                        statusPriority[a.status] <=>
                        statusPriority[b.status]

                    if (priorityCompare != 0) {
                        return priorityCompare
                    }

                    return a.path.toLowerCase() <=>
                           b.path.toLowerCase()
                }

                def totalFiles =
                    changes.size()

                def addedFiles =
                    changes.count {
                        it.status == "E"
                    }

                def modifiedFiles =
                    changes.count {
                        it.status == "D"
                    }

                def deletedFiles =
                    changes.count {
                        it.status == "S"
                    }

                def formatNumber = { value ->

                    def text =
                        value.toString()

                    def result = ""

                    while (text.length() > 3) {

                        result =
                            "." +
                            text.substring(
                                text.length() - 3
                            ) +
                            result

                        text =
                            text.substring(
                                0,
                                text.length() - 3
                            )
                    }

                    return text + result
                }

                def htmlEscape = { value ->

                    return (value ?: '')
                        .toString()
                        .replace('&', '&amp;')
                        .replace('<', '&lt;')
                        .replace('>', '&gt;')
                        .replace('"', '&quot;')
                }

                def changeRows = ""

                if (!changeDataAvailable) {

                    changeRows = """
                        <tr>
                            <td colspan="4"
                                align="center"
                                style="
                                    padding: 20px 16px;
                                    color: #637184;
                                    font-family: Arial, Helvetica, sans-serif;
                                    font-size: 13px;
                                    line-height: 20px;
                                    text-align: center;
                                ">
                                DB degisiklik analizi tamamlanamadi.
                            </td>
                        </tr>
                    """

                } else if (changes.isEmpty()) {

                    changeRows = """
                        <tr>
                            <td colspan="4"
                                align="center"
                                style="
                                    padding: 20px 16px;
                                    color: #637184;
                                    font-family: Arial, Helvetica, sans-serif;
                                    font-size: 13px;
                                    line-height: 20px;
                                    text-align: center;
                                ">
                                GPU_USER ve INNOVA_ODI semalarinda degisiklik bulunmadi.
                            </td>
                        </tr>
                    """

                } else {

                    changes.each { change ->

                        def badgeBackground = "#FFF5E0"
                        def badgeColor = "#865E14"
                        def badgeBorder = "#EAD8AB"
                        def statusTitle = "Degistirildi"

                        if (change.status == "E") {

                            badgeBackground = "#EAF6EE"
                            badgeColor = "#236C42"
                            badgeBorder = "#BCDCC7"
                            statusTitle = "Eklendi"

                        } else if (change.status == "S") {

                            badgeBackground = "#FBECEE"
                            badgeColor = "#9B3535"
                            badgeBorder = "#E8C3C7"
                            statusTitle = "Silindi"
                        }

                        changeRows += """
                            <tr>
                                <td align="center" valign="middle" bgcolor="#FFFFFF"
                                    style="padding: 14px 8px; border-bottom: 1px solid #DDE3E9; background-color: #FFFFFF; text-align: center;">
                                    <table role="presentation" align="center" cellpadding="0" cellspacing="0" border="0"
                                           style="margin: 0 auto; border-collapse: separate;">
                                        <tr>
                                            <td align="center" bgcolor="${badgeBackground}" title="${statusTitle}"
                                                style="padding: 4px 10px; border: 1px solid ${badgeBorder}; background-color: ${badgeBackground}; color: ${badgeColor}; font-family: Arial, Helvetica, sans-serif; font-size: 14px; line-height: 20px; font-weight: bold; text-align: center;">
                                                ${change.status}
                                            </td>
                                        </tr>
                                    </table>
                                </td>
                                <td align="left" valign="middle" bgcolor="#FFFFFF"
                                    style="padding: 14px 12px; border-bottom: 1px solid #DDE3E9; background-color: #FFFFFF; color: #202C39; font-family: Consolas, 'Courier New', monospace; font-size: 14px; line-height: 22px; text-align: left; word-wrap: break-word; overflow-wrap: anywhere; word-break: break-word;">
                                    ${htmlEscape(change.path)}
                                </td>
                                <td align="center" valign="middle" bgcolor="#FFFFFF"
                                    style="padding: 14px 8px; border-bottom: 1px solid #DDE3E9; background-color: #FFFFFF; color: #202C39; font-family: Arial, Helvetica, sans-serif; font-size: 15px; line-height: 22px; text-align: center;">
                                    ${formatNumber(change.added)}
                                </td>
                                <td align="center" valign="middle" bgcolor="#FFFFFF"
                                    style="padding: 14px 8px; border-bottom: 1px solid #DDE3E9; background-color: #FFFFFF; color: #202C39; font-family: Arial, Helvetica, sans-serif; font-size: 15px; line-height: 22px; text-align: center;">
                                    ${formatNumber(change.deleted)}
                                </td>
                            </tr>
                        """
                    }
                }

                def resultText = buildResult
                def statusBackground = "#F1F3F5"
                def statusColor = "#495057"
                def statusBorder = "#DEE2E6"

                if (buildResult == 'SUCCESS') {
                    resultText = "Basarili"
                    statusBackground = "#EAF7EF"
                    statusColor = "#216E39"
                    statusBorder = "#B7DFC5"
                } else if (buildResult == 'FAILURE') {
                    resultText = "Basarisiz"
                    statusBackground = "#FDECEC"
                    statusColor = "#A12B2B"
                    statusBorder = "#F2C1C1"
                } else if (buildResult == 'UNSTABLE') {
                    resultText = "Kararsiz"
                    statusBackground = "#FFF7E6"
                    statusColor = "#8A5A00"
                    statusBorder = "#F1D39A"
                } else if (buildResult == 'ABORTED') {
                    resultText = "Iptal Edildi"
                }

                def changedFileDisplay =
                    changeDataAvailable
                        ? formatNumber(totalFiles)
                        : "-"

                def changeSummaryTitle = ""
                def changeSummaryStatus = ""

                if (!changeDataAvailable) {
                    changeSummaryTitle = "DB degisiklik analizi tamamlanamadi"
                    changeSummaryStatus = "Dosya degisiklik bilgisi olusturulamadi."
                } else if (changes.isEmpty()) {
                    changeSummaryTitle = "Degisiklik bulunmadi"
                    changeSummaryStatus = "0 eklendi - 0 degistirildi - 0 silindi"
                } else {
                    changeSummaryTitle = "${formatNumber(totalFiles)} dosya degisti"
                    changeSummaryStatus =
                        "${formatNumber(addedFiles)} eklendi - " +
                        "${formatNumber(modifiedFiles)} degistirildi - " +
                        "${formatNumber(deletedFiles)} silindi"
                }

                def emailSubject =
                    "[Oracle DB DDL Sync][${buildResult}] DB DDL Senkronizasyonu - Build #${env.BUILD_NUMBER}"

                def emailBody = """
<!doctype html>
<html lang="tr" dir="ltr" xmlns="http://www.w3.org/1999/xhtml">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
<title>Oracle DB DDL Sync - Build #${htmlEscape(env.BUILD_NUMBER)}</title>
    <style type="text/css">
        html, body { margin:0 !important; padding:0 !important; width:100% !important; }
        body, table, td, th, p, a { -webkit-text-size-adjust:100%; -ms-text-size-adjust:100%; font-family:Arial, Helvetica, sans-serif; }
        table { border-collapse:collapse; border-spacing:0; }
        @media only screen and (max-width:600px) {
            .file-cell { padding:12px 5px !important; }
            .path-text { font-size:13px !important; word-break:break-all !important; }
        }
    </style>
</head>
<body bgcolor="#FFFFFF" style="margin:0; padding:0; width:100%; background-color:#FFFFFF; color:#202C39;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#FFFFFF" style="width:100%;">
        <tr>
            <td align="center" style="padding:28px 12px;">
                <table role="presentation" width="100%" align="center" cellpadding="1" cellspacing="0" border="0" bgcolor="#DDE3E9"
                       style="width:100%; max-width:780px; margin:0 auto; background-color:#DDE3E9;">
                    <tr>
                        <td bgcolor="#FFFFFF" style="padding:0;">
                            <table role="presentation" width="100%" align="center" cellpadding="0" cellspacing="0" border="0" bgcolor="#FFFFFF" style="width:100%;">

                    <tr>
                        <td style="padding:30px 32px 26px; border-bottom:1px solid #DDE3E9;">
                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;">
                                <tr>
                                    <td align="left" valign="top">
                                        <p style="margin:0 0 8px; font-size:12px; font-weight:700; letter-spacing:1.2px; color:#637184;">ORACLE DB DDL SYNC</p>
                                        <h1 style="margin:0; font-size:26px; line-height:34px; font-weight:700; color:#202C39;">Oracle DB DDL Senkronizasyonu</h1>
                                    </td>
                                    <td width="118" align="right" valign="top" style="width:118px; padding:0 0 0 20px;">
                                        <table role="presentation" align="right" cellpadding="0" cellspacing="0" border="0">
                                            <tr>
                                                <td align="center" bgcolor="${statusBackground}" style="padding:8px 14px; border:1px solid ${statusBorder}; background-color:${statusBackground}; color:${statusColor}; font-size:13px; font-weight:700; white-space:nowrap;">${htmlEscape(resultText).toUpperCase()}</td>
                                            </tr>
                                        </table>
                                    </td>
                                </tr>
                                <tr>
                                    <td colspan="2" align="left" style="padding:12px 0 0; font-size:15px; line-height:24px; color:#455466;">
                                        GPU_USER ve INNOVA_ODI semalarinin oracle-db-ddl-sync ile otomatik DDL senkronizasyonu tamamlandi.
                                    </td>
                                </tr>
                            </table>
                        </td>
                    </tr>

                    <tr>
                        <td style="padding:28px 32px 0;">
                            <h2 style="margin:0 0 12px; color:#202C39; font-size:17px;">Build Bilgileri</h2>
                            <table width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#FFFFFF" style="width:100%; border:1px solid #DDE3E9;">
                                <tbody>
                                    <tr>
                                        <th align="left" valign="top" style="width:190px; padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#202C39; font-size:14px; font-weight:700;">Repository</th>
                                        <td align="left" valign="top" style="padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#455466; font-size:14px;">${htmlEscape(env.GIT_REPO_NAME)}</td>
                                    </tr>
                                    <tr>
                                        <th align="left" valign="top" style="width:190px; padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#202C39; font-size:14px; font-weight:700;">Branch</th>
                                        <td align="left" valign="top" style="padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#455466; font-size:14px;">${htmlEscape(env.GIT_BRANCH)}</td>
                                    </tr>
                                    <tr>
                                        <th align="left" valign="top" style="width:190px; padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#202C39; font-size:14px; font-weight:700;">Commit</th>
                                        <td align="left" valign="top" style="padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#455466; font-family:Consolas, 'Courier New', monospace; font-size:14px;">${htmlEscape(shortCommitHash)}</td>
                                    </tr>
                                    <tr>
                                        <th align="left" valign="top" style="width:190px; padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#202C39; font-size:14px; font-weight:700;">Git Kullanicisi</th>
                                        <td align="left" valign="top" style="padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#455466; font-size:14px; font-weight:700;">${htmlEscape(gitUser)}</td>
                                    </tr>
                                    <tr>
                                        <th align="left" valign="top" style="width:190px; padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#202C39; font-size:14px; font-weight:700;">Push Durumu</th>
                                        <td align="left" valign="top" style="padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#455466; font-size:14px;">${htmlEscape(pushStatus)}</td>
                                    </tr>
                                    <tr>
                                        <th align="left" valign="top" style="width:190px; padding:12px 16px; color:#202C39; font-size:14px; font-weight:700;">Jenkins Job</th>
                                        <td align="left" valign="top" style="padding:12px 16px; color:#455466; font-size:14px;">${htmlEscape(env.JOB_NAME)}</td>
                                    </tr>
                                </tbody>
                            </table>
                        </td>
                    </tr>

                    <tr>
                        <td style="padding:28px 32px 0;">
                            <h2 style="margin:0 0 12px; color:#202C39; font-size:17px;">DB Degisiklikleri</h2>
                            <table width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#FFFFFF" style="width:100%; border:1px solid #DDE3E9;">
                                <tr>
                                    <td style="padding:16px 18px;">
                                        <p style="margin:0 0 6px; color:#202C39; font-size:15px; font-weight:700;">${htmlEscape(changeSummaryTitle)}</p>
                                        <p style="margin:0 0 3px; color:#455466; font-size:14px;">${htmlEscape(changeSummaryStatus)}</p>
                                    </td>
                                </tr>
                            </table>
                        </td>
                    </tr>

                    <tr>
                        <td style="padding:12px 32px 0;">
                            <table width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#FFFFFF" class="file-table" style="width:100%; table-layout:fixed; border:1px solid #DDE3E9;">
                                <thead>
                                    <tr>
                                        <th width="10%" align="center" class="file-cell" style="width:10%; padding:12px 8px; border-bottom:1px solid #DDE3E9; color:#202C39; font-size:14px; font-weight:700;">Durum</th>
                                        <th align="left" class="file-cell" style="padding:12px 12px; border-bottom:1px solid #DDE3E9; color:#202C39; font-size:14px; font-weight:700;">Dosya</th>
                                        <th width="14%" align="center" class="file-cell" style="width:14%; padding:12px 8px; border-bottom:1px solid #DDE3E9; color:#202C39; font-size:14px; font-weight:700;">Eklenen</th>
                                        <th width="14%" align="center" class="file-cell" style="width:14%; padding:12px 8px; border-bottom:1px solid #DDE3E9; color:#202C39; font-size:14px; font-weight:700;">Silinen</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    ${changeRows}
                                </tbody>
                            </table>
                            <p style="margin:10px 0 0; color:#637184; font-size:13px;">
                                <b>E</b>: Eklendi &nbsp;&nbsp; <b>D</b>: Degistirildi &nbsp;&nbsp; <b>S</b>: Silindi
                            </p>
                        </td>
                    </tr>

                    <tr>
                        <td style="padding:26px 32px 30px;">
                            <table role="presentation" align="left" cellpadding="0" cellspacing="0" border="0">
                                <tr>
                                    <td align="center" bgcolor="#364A5E" style="border:1px solid #364A5E; background-color:#364A5E;">
                                        <a href="${env.BUILD_URL}" style="display:inline-block; width:138px; padding:12px 22px; color:#FFFFFF; font-size:14px; font-weight:700; text-decoration:none; text-align:center;">
                                            <span style="color:#FFFFFF;">Build Detayini Ac</span>
                                        </a>
                                    </td>
                                </tr>
                            </table>
                        </td>
                    </tr>

                    <tr>
                        <td align="left" bgcolor="#FFFFFF" style="padding:17px 32px; border-top:1px solid #DDE3E9; background-color:#FFFFFF; color:#637184; font-size:12px;">Bu bildirim oracle-db-ddl-sync Jenkins pipeline'i tarafindan otomatik olarak olusturulmustur. Test asamasinda yalniz ${htmlEscape(env.NOTIFY_TO)} adresine gonderilir.</td>
                    </tr>
                            </table>
                        </td>
                    </tr>
                </table>
            </td>
        </tr>
    </table>
</body>
</html>
                """

                emailext(
                    to: "${env.NOTIFY_TO}",
                    subject: emailSubject,
                    body: emailBody,
                    mimeType: 'text/html; charset=UTF-8'
                )
            }
        }
    }
}
