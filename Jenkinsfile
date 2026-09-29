// oracle-db-ddl-sync: gpu-db icin DDL export + push job.
// Eski Jenkinsfile'daki SSH+remote-script yaklasimini degistirir:
// artik Oracle'a network uzerinden dogrudan baglanip DBMS_METADATA.GET_DDL
// cagiran bir Python paketi calisir; sonuc gpu-db checkout'una yazilir ve
// (credential'lar tanimliysa) push edilir.
//
// Baska bir ekip bu Jenkinsfile'i degistirmeden yeniden kullanabilir: kendi
// hedef git reposunda yazma yetkisi olan bir Bitbucket kullanicisi ve kendi
// Oracle DB erisimleri icin Jenkins > Credentials altinda uygun turde
// (asagidaki *_CREDENTIAL_ID parametrelerinde belirtilen Kind ile ayni)
// credential olusturur; build baslatirken bu parametreler birer dropdown
// olarak gorunur, kendi credential'larini secer. Kod degismez.

pipeline {
    agent any

    options {
        disableConcurrentBuilds()
    }

    parameters {
        string(
            name: 'GIT_REPO_NAME',
            defaultValue: 'gpu-db',
            description: 'Hedef DDL reposunun goruntulenen adi (yalniz build raporu/mail icin kullanilir).'
        )
        string(
            name: 'GIT_BRANCH',
            defaultValue: 'master',
            description: 'DDL degisikliklerinin push edilecegi hedef branch.'
        )
        string(
            name: 'GIT_REPO_URL',
            defaultValue: 'https://tlcbitbucket.innova.com.tr/scm/skyrsm/gpu-db.git',
            description: 'DDL dosyalarinin yazilacagi ve push edilecegi git reposunun URL\'i.'
        )
        credentials(
            name: 'BITBUCKET_CREDENTIAL_ID',
            defaultValue: 'gpu-db-http-oracle-ddl-sync',
            description: 'GIT_REPO_URL icin okuma+yazma yetkili credential. Listede gormuyorsaniz once Jenkins > Credentials altinda (Kind: Username with password) olusturun.',
            credentialType: 'com.cloudbees.plugins.credentials.impl.UsernamePasswordCredentialsImpl',
            required: true
        )
        credentials(
            name: 'ORACLE_DSN_CREDENTIAL_ID',
            defaultValue: 'gpu-oracle-ddl-sync-dsn',
            description: 'Oracle baglanti bilgisini (host:port/service_name) tasiyan credential. Listede gormuyorsaniz once Jenkins > Credentials altinda (Kind: Secret text) olusturun.',
            credentialType: 'org.jenkinsci.plugins.plaincredentials.impl.StringCredentialsImpl',
            required: true
        )
        credentials(
            name: 'GPU_USER_DB_CREDENTIAL_ID',
            defaultValue: 'gpu-oracle-ddl-sync-gpu-user-db',
            description: 'Birinci Oracle semasinin kullanici/sifresini tasiyan credential (Kind: Username with password).',
            credentialType: 'com.cloudbees.plugins.credentials.impl.UsernamePasswordCredentialsImpl',
            required: true
        )
        credentials(
            name: 'INNOVA_ODI_DB_CREDENTIAL_ID',
            defaultValue: 'gpu-oracle-ddl-sync-innova-odi-db',
            description: 'Ikinci Oracle semasinin kullanici/sifresini tasiyan credential (Kind: Username with password).',
            credentialType: 'com.cloudbees.plugins.credentials.impl.UsernamePasswordCredentialsImpl',
            required: true
        )
        string(
            name: 'CONFIG_PATH',
            defaultValue: 'oracle-db-ddl-sync/config/example.toml',
            description: 'oracle-db-ddl-sync CLI icin config dosyasi yolu (checkout workspace koku baz alinir). Farkli sema/dizin duzeni icin kendi config dosyanizi ekleyip yolunu buraya yazin.'
        )
        credentials(
            name: 'NOTIFY_TO_CREDENTIAL_ID',
            defaultValue: 'gpu-oracle-ddl-sync-notify-to',
            description: 'Build sonuc mailinin gonderilecegi adres(ler)i tasiyan credential (Kind: Secret text). Icerik virgul (,) veya noktali virgul (;) ile ayrilmis adres listesi olmalidir. Listede gormuyorsaniz once Jenkins > Credentials altinda olusturun.',
            credentialType: 'org.jenkinsci.plugins.plaincredentials.impl.StringCredentialsImpl',
            required: true
        )
    }

    environment {
        // Bu iki deger shell adimlarinda gercek process environment variable
        // olarak gerekli (CLI'in kendisi bunlari okuyor); digerleri Groovy
        // tarafinda dogrudan params.* olarak kullaniliyor.
        GIT_REPO_URL = "${params.GIT_REPO_URL}"
        CONFIG_PATH = "${params.CONFIG_PATH}"
    }

    triggers {
        cron('20 7,19 * * *')
    }

    stages {
        stage('Checkout gpu-db master') {
            steps {
                dir('gpu-db') {
                    git branch: "${params.GIT_BRANCH}",
                        credentialsId: "${params.BITBUCKET_CREDENTIAL_ID}",
                        url: "${params.GIT_REPO_URL}"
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
                        credentialsId: "${params.ORACLE_DSN_CREDENTIAL_ID}",
                        variable: 'ORACLE_DSN'
                    ),
                    usernamePassword(
                        credentialsId: "${params.GPU_USER_DB_CREDENTIAL_ID}",
                        usernameVariable: 'GPU_USER_DB_USER',
                        passwordVariable: 'GPU_USER_DB_PASSWORD'
                    ),
                    usernamePassword(
                        credentialsId: "${params.INNOVA_ODI_DB_CREDENTIAL_ID}",
                        usernameVariable: 'INNOVA_ODI_DB_USER',
                        passwordVariable: 'INNOVA_ODI_DB_PASSWORD'
                    ),
                    usernamePassword(
                        credentialsId: "${params.BITBUCKET_CREDENTIAL_ID}",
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
                                oracle-db-ddl-sync/.venv/bin/oracle-db-ddl-sync \
                                    --config "$CONFIG_PATH" \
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
<html lang="tr" dir="ltr"
      xmlns="http://www.w3.org/1999/xhtml"
      xmlns:v="urn:schemas-microsoft-com:vml"
      xmlns:o="urn:schemas-microsoft-com:office:office">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="x-apple-disable-message-reformatting">
<title>Oracle DB DDL Sync - Build #${htmlEscape(env.BUILD_NUMBER)}</title>

    <!--[if mso]>
    <xml>
        <o:OfficeDocumentSettings>
            <o:PixelsPerInch>96</o:PixelsPerInch>
        </o:OfficeDocumentSettings>
    </xml>
    <style type="text/css">
        body, table, td, th, p, h1, h2, a { font-family:Arial, Helvetica, sans-serif !important; }
        table { border-collapse:collapse; }
        .path-text { word-break:break-all !important; }
    </style>
    <![endif]-->

    <style type="text/css">
html, body { margin:0 !important; padding:0 !important; width:100% !important; }
        body, table, td, th, p, a { -webkit-text-size-adjust:100%; -ms-text-size-adjust:100%; }
        table, td, th { mso-table-lspace:0pt; mso-table-rspace:0pt; }
        table { border-spacing:0; }
        p, h1, h2 { margin:0; }
        a[x-apple-data-detectors] { color:inherit !important; text-decoration:none !important; }
        a:focus-visible { outline:2px solid #758DA6; outline-offset:4px; }

        @media only screen and (min-width:601px) {
            .col-status { width:70px !important; }
            .col-number { width:84px !important; }
        }

        @media only screen and (max-width:600px) {
            .shell-pad { padding:12px 8px !important; }
            .content-pad { padding-left:18px !important; padding-right:18px !important; }
            .header-pad { padding-top:24px !important; padding-bottom:24px !important; }
            .header-main, .header-status { display:block !important; width:auto !important; }
            .header-status { padding:16px 0 0 !important; text-align:left !important; }
            .status-table { float:none !important; margin:0 !important; }
            .header-title { font-size:25px !important; line-height:32px !important; }
            .section-pad { padding-top:24px !important; }
            .metric-column { display:block !important; width:100% !important; max-width:100% !important; min-width:0 !important; }
            .metric-inset { padding:0 0 10px !important; }
            .metric-last { padding-bottom:0 !important; }
            .metric-value { font-size:21px !important; line-height:28px !important; }
            .metric-content { padding:14px 16px !important; }
            .meta-key, .meta-value { display:block !important; width:auto !important; }
            .meta-key { padding:12px 14px 2px !important; border-bottom:0 !important; }
            .meta-value { padding:0 14px 12px !important; }
            .col-status { width:54px !important; }
            .col-number { width:66px !important; }
            .file-head { padding:11px 5px !important; font-size:13px !important; line-height:20px !important; }
            .file-cell { padding:12px 5px !important; }
            .path-text { font-size:13px !important; line-height:21px !important; }
            .footer-pad { padding-top:16px !important; padding-bottom:16px !important; }
        }

        @media only screen and (max-width:360px) {
            .content-pad { padding-left:14px !important; padding-right:14px !important; }
            .col-status { width:48px !important; }
            .col-number { width:60px !important; }
            .file-head, .file-cell { padding-left:4px !important; padding-right:4px !important; }
        }
    </style>

</head>
<body bgcolor="#FFFFFF"
      style="margin:0; padding:0; width:100%; background-color:#FFFFFF; color:#202C39; font-family:Arial, Helvetica, sans-serif;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
           bgcolor="#FFFFFF"
           style="width:100%; border-collapse:collapse; background-color:#FFFFFF;">
        <tr>
            <td align="center" class="shell-pad" style="padding:28px 12px;">
                <!--[if mso]>
                <table role="presentation" width="780" align="center" cellpadding="0" cellspacing="0" border="0">
                    <tr><td>
                <![endif]-->

                <table role="presentation"
                       width="100%"
                       align="center"
                       cellpadding="1"
                       cellspacing="0"
                       border="0"
                       bgcolor="#DDE3E9"
                       style="
                           width: 100%;
                           max-width: 780px;
                           margin: 0 auto;
                           background-color: #DDE3E9;
                           border-collapse: separate;
                       ">
                    <tr>
                        <td bgcolor="#FFFFFF"
                            style="
                                padding: 0;
                                background-color: #FFFFFF;
                            ">

                            <table role="presentation"
                                   width="100%"
                                   align="center"
                                   cellpadding="0"
                                   cellspacing="0"
                                   border="0"
                                   bgcolor="#FFFFFF"
                                   class="email-card"
                                   style="
                                       width: 100%;
                                       border-collapse: separate;
                                       background-color: #FFFFFF;
                                   ">

                    <!-- BASLIK -->
                    <tr>
                        <td class="content-pad header-pad" style="padding:30px 32px 26px; border-bottom:1px solid #DDE3E9;">
                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%; border-collapse:collapse;">
                                <tr>
                                    <td class="header-main" align="left" valign="top" style="text-align:left;">
                                        <p style="margin:0 0 8px; font-family:Arial, Helvetica, sans-serif; font-size:12px; line-height:18px; font-weight:700; letter-spacing:1.2px; color:#637184;">ORACLE DB DDL SYNC</p>
                                        <h1 class="header-title" style="margin:0; font-family:Arial, Helvetica, sans-serif; font-size:26px; line-height:34px; font-weight:700; word-wrap:break-word; overflow-wrap:anywhere; color:#202C39;">Oracle DB DDL Senkronizasyonu</h1>
                                    </td>
                                    <td width="118" class="header-status" align="right" valign="top" style="width:118px; padding:0 0 0 20px; text-align:right;">
                                        <table role="presentation" class="status-table" align="right" cellpadding="0" cellspacing="0" border="0" style="border-collapse:separate;">
                                            <tr>
                                                <td align="center" bgcolor="${statusBackground}" style="padding:8px 14px; border:1px solid ${statusBorder}; background-color:${statusBackground}; color:${statusColor}; font-family:Arial, Helvetica, sans-serif; font-size:13px; line-height:20px; font-weight:700; text-align:center; white-space:nowrap;">${htmlEscape(resultText).toUpperCase()}</td>
                                            </tr>
                                        </table>
                                    </td>
                                </tr>
                                <tr>
                                    <td colspan="2" align="left" style="padding:12px 0 0; font-family:Arial, Helvetica, sans-serif; font-size:15px; line-height:24px; color:#455466; text-align:left;">
                                        GPU_USER ve INNOVA_ODI semalarinin oracle-db-ddl-sync ile otomatik DDL senkronizasyonu tamamlandi.
                                    </td>
                                </tr>
                            </table>
                        </td>
                    </tr>

                    <!-- ESIT GENISLIKTE OZET KARTLARI / MSO HAYALET TABLO -->
                    <tr>
                        <td class="content-pad section-pad" align="left" style="padding:24px 26px 0; font-size:0; text-align:left;">
                            <!--[if mso]>
                            <table role="presentation" width="726" cellpadding="0" cellspacing="0" border="0"><tr>
                            <![endif]-->

                            <!--[if mso]><td width="242" valign="top"><![endif]-->
                            <div class="metric-column" style="display:inline-block; width:33.3333%; min-width:160px; max-width:242px; vertical-align:top;">
                                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%; border-collapse:separate;">
                                    <tr>
                                        <td class="metric-inset" style="padding:0 6px;">
                                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#FFFFFF" class="metric-card" style="width:100%; border:1px solid #DDE3E9; border-collapse:separate; background-color:#FFFFFF;">
                                                <tr>
                                                    <td class="metric-content" align="left" style="padding:16px 18px; text-align:left;">
                                                        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%; border-collapse:collapse;">
                                                            <tr>
                                                                <td class="metric-label" style="font-family:Arial, Helvetica, sans-serif; font-size:12px; line-height:18px; font-weight:700; letter-spacing:0.7px; color:#637184; text-align:left;">BUILD</td>
                                                            </tr>
                                                            <tr>
                                                                <td class="metric-value" style="padding-top:6px; font-family:Arial, Helvetica, sans-serif; font-size:22px; line-height:28px; font-weight:700; color:#202C39; text-align:left;">#${htmlEscape(env.BUILD_NUMBER)}</td>
                                                            </tr>
                                                        </table>
                                                    </td>
                                                </tr>
                                            </table>
                                        </td>
                                    </tr>
                                </table>
                            </div><!--[if mso]></td><![endif]-->

                            <!--[if mso]><td width="242" valign="top"><![endif]-->
                            <div class="metric-column" style="display:inline-block; width:33.3333%; min-width:160px; max-width:242px; vertical-align:top;">
                                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%; border-collapse:separate;">
                                    <tr>
                                        <td class="metric-inset" style="padding:0 6px;">
                                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#FFFFFF" class="metric-card" style="width:100%; border:1px solid #DDE3E9; border-collapse:separate; background-color:#FFFFFF;">
                                                <tr>
                                                    <td class="metric-content" align="left" style="padding:16px 18px; text-align:left;">
                                                        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%; border-collapse:collapse;">
                                                            <tr>
                                                                <td class="metric-label" style="font-family:Arial, Helvetica, sans-serif; font-size:12px; line-height:18px; font-weight:700; letter-spacing:0.7px; color:#637184; text-align:left;">SURE</td>
                                                            </tr>
                                                            <tr>
                                                                <td class="metric-value" style="padding-top:6px; font-family:Arial, Helvetica, sans-serif; font-size:22px; line-height:28px; font-weight:700; color:#202C39; text-align:left;">${htmlEscape(buildDuration)}</td>
                                                            </tr>
                                                        </table>
                                                    </td>
                                                </tr>
                                            </table>
                                        </td>
                                    </tr>
                                </table>
                            </div><!--[if mso]></td><![endif]-->

                            <!--[if mso]><td width="242" valign="top"><![endif]-->
                            <div class="metric-column" style="display:inline-block; width:33.3333%; min-width:160px; max-width:242px; vertical-align:top;">
                                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%; border-collapse:separate;">
                                    <tr>
                                        <td class="metric-inset metric-last" style="padding:0 6px;">
                                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#FFFFFF" class="metric-card" style="width:100%; border:1px solid #DDE3E9; border-collapse:separate; background-color:#FFFFFF;">
                                                <tr>
                                                    <td class="metric-content" align="left" style="padding:16px 18px; text-align:left;">
                                                        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%; border-collapse:collapse;">
                                                            <tr>
                                                                <td class="metric-label" style="font-family:Arial, Helvetica, sans-serif; font-size:12px; line-height:18px; font-weight:700; letter-spacing:0.7px; color:#637184; text-align:left;">DEGISEN DOSYA</td>
                                                            </tr>
                                                            <tr>
                                                                <td class="metric-value" style="padding-top:6px; font-family:Arial, Helvetica, sans-serif; font-size:22px; line-height:28px; font-weight:700; color:#202C39; text-align:left;">${changedFileDisplay}</td>
                                                            </tr>
                                                        </table>
                                                    </td>
                                                </tr>
                                            </table>
                                        </td>
                                    </tr>
                                </table>
                            </div><!--[if mso]></td><![endif]-->

                            <!--[if mso]></tr></table><![endif]-->
                        </td>
                    </tr>

                    <!-- BUILD BILGILERI -->
                    <tr>
                        <td class="content-pad section-pad" align="left" style="padding:28px 32px 0; text-align:left;">
                            <h2 id="build-bilgileri" style="margin:0 0 12px; color:#202C39; font-family:Arial, Helvetica, sans-serif; font-size:17px; line-height:24px; font-weight:700; text-align:left;">Build Bilgileri</h2>
                            <table aria-labelledby="build-bilgileri" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#FFFFFF" class="meta-table" style="width:100%; table-layout:fixed; border:1px solid #DDE3E9; border-collapse:separate; background-color:#FFFFFF;">
                                <tbody>
                                    <tr>
                                        <th scope="row" width="190" align="left" valign="top" class="meta-key" style="width:190px; padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#202C39; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:22px; font-weight:700; text-align:left;">Repository</th>
                                        <td align="left" valign="top" class="meta-value" style="padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#455466; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:22px; font-weight:400; text-align:left; word-wrap:break-word; overflow-wrap:anywhere;">${htmlEscape(params.GIT_REPO_NAME)}</td>
                                    </tr>
                                    <tr>
                                        <th scope="row" width="190" align="left" valign="top" class="meta-key" style="width:190px; padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#202C39; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:22px; font-weight:700; text-align:left;">Branch</th>
                                        <td align="left" valign="top" class="meta-value" style="padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#455466; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:22px; font-weight:400; text-align:left; word-wrap:break-word; overflow-wrap:anywhere;">${htmlEscape(params.GIT_BRANCH)}</td>
                                    </tr>
                                    <tr>
                                        <th scope="row" width="190" align="left" valign="top" class="meta-key" style="width:190px; padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#202C39; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:22px; font-weight:700; text-align:left;">Commit</th>
                                        <td align="left" valign="top" class="meta-value" style="padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#455466; font-family:Consolas, 'Courier New', monospace; font-size:14px; line-height:22px; font-weight:400; text-align:left; word-wrap:break-word; overflow-wrap:anywhere;">${htmlEscape(shortCommitHash)}</td>
                                    </tr>
                                    <tr>
                                        <th scope="row" width="190" align="left" valign="top" class="meta-key" style="width:190px; padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#202C39; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:22px; font-weight:700; text-align:left;">Git Kullanicisi</th>
                                        <td align="left" valign="top" class="meta-value" style="padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#455466; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:22px; font-weight:700; text-align:left; word-wrap:break-word; overflow-wrap:anywhere;">${htmlEscape(gitUser)}</td>
                                    </tr>
                                    <tr>
                                        <th scope="row" width="190" align="left" valign="top" class="meta-key" style="width:190px; padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#202C39; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:22px; font-weight:700; text-align:left;">Push Durumu</th>
                                        <td align="left" valign="top" class="meta-value" style="padding:12px 16px; border-bottom:1px solid #DDE3E9; color:#455466; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:22px; font-weight:400; text-align:left; word-wrap:break-word; overflow-wrap:anywhere;">${htmlEscape(pushStatus)}</td>
                                    </tr>
                                    <tr>
                                        <th scope="row" width="190" align="left" valign="top" class="meta-key" style="width:190px; padding:12px 16px; color:#202C39; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:22px; font-weight:700; text-align:left;">Jenkins Job</th>
                                        <td align="left" valign="top" class="meta-value" style="padding:12px 16px; color:#455466; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:22px; font-weight:400; text-align:left; word-wrap:break-word; overflow-wrap:anywhere;">${htmlEscape(env.JOB_NAME)}</td>
                                    </tr>
                                </tbody>
                            </table>
                        </td>
                    </tr>

                    <!-- DB DEGISIKLIKLERI -->
                    <tr>
                        <td class="content-pad section-pad" align="left" style="padding:28px 32px 0; text-align:left;">
                            <h2 id="db-degisiklikleri" style="margin:0 0 12px; color:#202C39; font-family:Arial, Helvetica, sans-serif; font-size:17px; line-height:24px; font-weight:700; text-align:left;">DB Degisiklikleri</h2>
                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#FFFFFF" style="width:100%; border:1px solid #DDE3E9; border-collapse:separate; background-color:#FFFFFF;">
                                <tr>
                                    <td align="left" style="padding:16px 18px; text-align:left;">
                                        <p style="margin:0 0 6px; color:#202C39; font-family:Arial, Helvetica, sans-serif; font-size:15px; line-height:23px; font-weight:700;">${htmlEscape(changeSummaryTitle)}</p>
                                        <p style="margin:0 0 3px; color:#455466; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:23px;">${htmlEscape(changeSummaryStatus)}</p>
                                    </td>
                                </tr>
                            </table>
                        </td>
                    </tr>

                    <!-- DOSYA TABLOSU -->
                    <tr>
                        <td class="content-pad" align="left" style="padding:12px 32px 0; text-align:left;">
                            <table aria-labelledby="db-degisiklikleri" aria-describedby="durum-aciklamalari" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#FFFFFF" class="file-table" style="width:100%; table-layout:fixed; border:1px solid #DDE3E9; border-collapse:collapse; background-color:#FFFFFF;">
                                <thead>
                                    <tr>
                                        <th scope="col" width="10%" align="center" class="col-status file-head" style="width:10%; padding:12px 8px; border-bottom:1px solid #DDE3E9; color:#202C39; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:21px; font-weight:700; word-wrap:break-word; overflow-wrap:anywhere; text-align:center;">Durum</th>
                                        <th scope="col" align="left" class="file-head" style="padding:12px 12px; border-bottom:1px solid #DDE3E9; color:#202C39; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:21px; font-weight:700; word-wrap:break-word; overflow-wrap:anywhere; text-align:left;">Dosya</th>
                                        <th scope="col" width="14%" align="center" class="col-number file-head" style="width:14%; padding:12px 8px; border-bottom:1px solid #DDE3E9; color:#202C39; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:21px; font-weight:700; word-wrap:break-word; overflow-wrap:anywhere; text-align:center;">Eklenen</th>
                                        <th scope="col" width="14%" align="center" class="col-number file-head" style="width:14%; padding:12px 8px; border-bottom:1px solid #DDE3E9; color:#202C39; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:21px; font-weight:700; word-wrap:break-word; overflow-wrap:anywhere; text-align:center;">Silinen</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    ${changeRows}
                                </tbody>
                            </table>
                            <p id="durum-aciklamalari" style="margin:10px 0 0; color:#637184; font-family:Arial, Helvetica, sans-serif; font-size:13px; line-height:22px; text-align:left;">
                                <span style="display:inline-block; white-space:nowrap; padding-right:14px;"><b>E</b>: Eklendi</span>
                                <span style="display:inline-block; white-space:nowrap; padding-right:14px;"><b>D</b>: Degistirildi</span>
                                <span style="display:inline-block; white-space:nowrap;"><b>S</b>: Silindi</span>
                            </p>
                        </td>
                    </tr>

                    <!-- BAGLANTI -->
                    <tr>
                        <td class="content-pad" align="left" style="padding:26px 32px 30px; text-align:left;">
                            <!--[if mso]>
                            <v:rect xmlns:v="urn:schemas-microsoft-com:vml" xmlns:w="urn:schemas-microsoft-com:office:word"
                                    href="${env.BUILD_URL}" fillcolor="#364A5E" strokecolor="#364A5E"
                                    style="height:46px; width:184px; v-text-anchor:middle;">
                                <w:anchorlock/>
                                <center style="font-family:Arial, Helvetica, sans-serif; color:#FFFFFF; font-size:14px; font-weight:bold;">Build Detayini Ac</center>
                            </v:rect>
                            <![endif]-->
                            <!--[if !mso]><!-->
                            <table role="presentation" align="left" cellpadding="0" cellspacing="0" border="0" style="border-collapse:separate;">
                                <tr>
                                    <td align="center" bgcolor="#364A5E" style="border:1px solid #364A5E; background-color:#364A5E; text-align:center;">
                                        <a href="${env.BUILD_URL}" style="display:inline-block; width:138px; padding:12px 22px; color:#FFFFFF; font-family:Arial, Helvetica, sans-serif; font-size:14px; line-height:20px; font-weight:700; text-decoration:none; text-align:center;">
                                            <span style="color:#FFFFFF;">Build Detayini Ac</span>
                                        </a>
                                    </td>
                                </tr>
                            </table>
                            <!--<![endif]-->
                        </td>
                    </tr>

                    <!-- ALT BILGI -->
                    <tr>
                        <td align="left" bgcolor="#FFFFFF" class="content-pad footer-pad" style="padding:17px 32px; border-top:1px solid #DDE3E9; background-color:#FFFFFF; color:#637184; font-family:Arial, Helvetica, sans-serif; font-size:12px; line-height:20px; text-align:left;">Bu bildirim oracle-db-ddl-sync Jenkins pipeline'i tarafindan otomatik olarak olusturulmustur. Alici listesi '${htmlEscape(params.NOTIFY_TO_CREDENTIAL_ID)}' credential'i ile yonetilir.</td>
                    </tr>
                            </table>
                        </td>
                    </tr>
                </table>

                <!--[if mso]></td></tr></table><![endif]-->
            </td>
        </tr>
    </table>
</body>
</html>

                """

                // Alici listesi bir credential'da tutulur (mail listesi de
                // erisim/dagitim bilgisi sayilir); withCredentials disinda
                // hicbir noktada params/env icinde acik durmaz.
                withCredentials([
                    string(
                        credentialsId: "${params.NOTIFY_TO_CREDENTIAL_ID}",
                        variable: 'NOTIFY_TO_RAW'
                    )
                ]) {
                    // emailext virgulle ayrilmis adres listesi bekler;
                    // credential icinde "a@x.com;b@x.com" gibi noktali
                    // virgulle yazilmasina da izin vermek icin donusturuluyor.
                    def recipients =
                        env.NOTIFY_TO_RAW
                            .split('[;,]')
                            .collect { it.trim() }
                            .findAll { it }
                            .join(',')

                    emailext(
                        to: recipients,
                        subject: emailSubject,
                        body: emailBody,
                        mimeType: 'text/html; charset=UTF-8'
                    )
                }
            }
        }
    }
}
