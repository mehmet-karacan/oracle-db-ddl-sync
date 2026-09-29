// oracle-db-ddl-sync: gpu-db için DDL export + push job.
// Eski Jenkinsfile'daki SSH+remote-script yaklaşımını değiştirir:
// artık Oracle'a network üzerinden doğrudan bağlanıp DBMS_METADATA.GET_DDL
// çağıran bir Python paketi çalışır; sonuç gpu-db checkout'una yazılır ve
// (credential'lar tanımlıysa) push edilir.
//
// Başka bir ekip bu Jenkinsfile'ı değiştirmeden yeniden kullanabilir: kendi
// hedef git reposunda yazma yetkisi olan bir Bitbucket kullanıcısı ve kendi
// Oracle DB erişimleri için Jenkins > Credentials altında uygun türde
// (aşağıdaki *_CREDENTIAL_ID parametrelerinde belirtilen Kind ile aynı)
// credential oluşturur; build başlatırken bu parametreler birer dropdown
// olarak görünür, kendi credential'larını seçer. Kod değişmez.

pipeline {
    agent any

    options {
        disableConcurrentBuilds()
    }

    parameters {
        string(
            name: 'GIT_REPO_NAME',
            defaultValue: 'gpu-db',
            description: 'Hedef DDL reposunun görüntülenen adı (yalnız build raporu/mail için kullanılır).'
        )
        string(
            name: 'GIT_BRANCH',
            defaultValue: 'master',
            description: 'DDL değişikliklerinin push edileceği hedef branch.'
        )
        string(
            name: 'GIT_REPO_URL',
            defaultValue: 'https://tlcbitbucket.innova.com.tr/scm/skyrsm/gpu-db.git',
            description: 'DDL dosyalarının yazılacağı ve push edileceği git reposunun URL\'i.'
        )
        credentials(
            name: 'BITBUCKET_CREDENTIAL_ID',
            defaultValue: 'gpu-db-http-oracle-ddl-sync',
            description: 'GIT_REPO_URL için okuma+yazma yetkili credential. Listede görmüyorsanız önce Jenkins > Credentials altında (Kind: Username with password) oluşturun.',
            credentialType: 'com.cloudbees.plugins.credentials.impl.UsernamePasswordCredentialsImpl',
            required: true
        )
        credentials(
            name: 'ORACLE_DSN_CREDENTIAL_ID',
            defaultValue: 'gpu-oracle-ddl-sync-dsn',
            description: 'Oracle bağlantı bilgisini (host:port/service_name) taşıyan credential. Listede görmüyorsanız önce Jenkins > Credentials altında (Kind: Secret text) oluşturun.',
            credentialType: 'org.jenkinsci.plugins.plaincredentials.impl.StringCredentialsImpl',
            required: true
        )
        credentials(
            name: 'GPU_USER_DB_CREDENTIAL_ID',
            defaultValue: 'gpu-oracle-ddl-sync-gpu-user-db',
            description: 'Birinci Oracle şemasının kullanıcı/şifresini taşıyan credential (Kind: Username with password).',
            credentialType: 'com.cloudbees.plugins.credentials.impl.UsernamePasswordCredentialsImpl',
            required: true
        )
        credentials(
            name: 'INNOVA_ODI_DB_CREDENTIAL_ID',
            defaultValue: 'gpu-oracle-ddl-sync-innova-odi-db',
            description: 'İkinci Oracle şemasının kullanıcı/şifresini taşıyan credential (Kind: Username with password).',
            credentialType: 'com.cloudbees.plugins.credentials.impl.UsernamePasswordCredentialsImpl',
            required: true
        )
        string(
            name: 'CONFIG_PATH',
            defaultValue: 'oracle-db-ddl-sync/config/example.toml',
            description: 'oracle-db-ddl-sync CLI için config dosyası yolu (checkout workspace kökü baz alınır). Farklı şema/dizin düzeni için kendi config dosyanızı ekleyip yolunu buraya yazın.'
        )
        credentials(
            name: 'NOTIFY_TO_CREDENTIAL_ID',
            defaultValue: 'gpu-oracle-ddl-sync-notify-to',
            description: 'Build sonuç mailinin gönderileceği adres(ler)i taşıyan credential (Kind: Secret text). İçerik virgül (,) veya noktalı virgül (;) ile ayrılmış adres listesi olmalıdır. Listede görmüyorsanız önce Jenkins > Credentials altında oluşturun.',
            credentialType: 'org.jenkinsci.plugins.plaincredentials.impl.StringCredentialsImpl',
            required: true
        )
        string(
            name: 'MAIL_TEMPLATE_PATH',
            defaultValue: 'oracle-db-ddl-sync/templates/mail_report.html',
            description: 'Build sonuç mailinin HTML gövdesi için şablon dosyası yolu (checkout workspace kökü baz alınır). Farklı bir görsel tasarım isteyen ekip kendi HTML dosyasını ekleyip yolunu buraya yazar; Jenkinsfile koduna dokunmaz. Şablonun {{...}} yer tutucularını korumak zorunludur, bkz. templates/mail_report.html başındaki yorum.'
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
                    "Push aşamasına ulaşılamadı."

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
                            "Değişiklikler Bitbucket'a başarıyla gönderildi."

                    } else if (pushResult == 'NO_CHANGE') {

                        pushStatus =
                            "Değişiklik bulunmadı. Push işlemi yapılmadı."

                    } else if (pushResult == 'FAILURE') {

                        pushStatus =
                            "Bitbucket push işlemi tamamlanamadı."
                    }
                }

                /*
                 * ============================================================
                 * DB DEĞİŞİKLİKLERİNİ HAZIRLA
                 * ============================================================
                 *
                 * Git:
                 * A = Added
                 * M = Modified
                 * D = Deleted
                 *
                 * Mail:
                 * E = Eklendi
                 * D = Değiştirildi
                 * S = Silindi
                 *
                 * Sıralama:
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
                                DB değişiklik analizi tamamlanamadı.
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
                                GPU_USER ve INNOVA_ODI şemalarında değişiklik bulunmadı.
                            </td>
                        </tr>
                    """

                } else {

                    changes.each { change ->

                        def badgeBackground = "#FFF5E0"
                        def badgeColor = "#865E14"
                        def badgeBorder = "#EAD8AB"
                        def statusTitle = "Değiştirildi"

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
                    resultText = "Başarılı"
                    statusBackground = "#EAF7EF"
                    statusColor = "#216E39"
                    statusBorder = "#B7DFC5"
                } else if (buildResult == 'FAILURE') {
                    resultText = "Başarısız"
                    statusBackground = "#FDECEC"
                    statusColor = "#A12B2B"
                    statusBorder = "#F2C1C1"
                } else if (buildResult == 'UNSTABLE') {
                    resultText = "Kararsız"
                    statusBackground = "#FFF7E6"
                    statusColor = "#8A5A00"
                    statusBorder = "#F1D39A"
                } else if (buildResult == 'ABORTED') {
                    resultText = "İptal Edildi"
                }

                def changedFileDisplay =
                    changeDataAvailable
                        ? formatNumber(totalFiles)
                        : "-"

                def changeSummaryTitle = ""
                def changeSummaryStatus = ""

                if (!changeDataAvailable) {
                    changeSummaryTitle = "DB değişiklik analizi tamamlanamadı"
                    changeSummaryStatus = "Dosya değişiklik bilgisi oluşturulamadı."
                } else if (changes.isEmpty()) {
                    changeSummaryTitle = "Değişiklik bulunmadı"
                    changeSummaryStatus = "0 eklendi - 0 değiştirildi - 0 silindi"
                } else {
                    changeSummaryTitle = "${formatNumber(totalFiles)} dosya değişti"
                    changeSummaryStatus =
                        "${formatNumber(addedFiles)} eklendi - " +
                        "${formatNumber(modifiedFiles)} değiştirildi - " +
                        "${formatNumber(deletedFiles)} silindi"
                }

                def emailSubject =
                    "[Oracle DB DDL Sync][${buildResult}] DB DDL Senkronizasyonu - Build #${env.BUILD_NUMBER}"

                def emailBody =
                    readFile(params.MAIL_TEMPLATE_PATH)
                        .replace('{{BUILD_NUMBER}}', htmlEscape(env.BUILD_NUMBER))
                        .replace('{{STATUS_BACKGROUND}}', statusBackground)
                        .replace('{{STATUS_BORDER}}', statusBorder)
                        .replace('{{STATUS_COLOR}}', statusColor)
                        .replace('{{RESULT_TEXT_UPPER}}', htmlEscape(resultText).toUpperCase())
                        .replace('{{BUILD_DURATION}}', htmlEscape(buildDuration))
                        .replace('{{CHANGED_FILE_DISPLAY}}', changedFileDisplay)
                        .replace('{{GIT_REPO_NAME}}', htmlEscape(params.GIT_REPO_NAME))
                        .replace('{{GIT_BRANCH}}', htmlEscape(params.GIT_BRANCH))
                        .replace('{{SHORT_COMMIT_HASH}}', htmlEscape(shortCommitHash))
                        .replace('{{GIT_USER}}', htmlEscape(gitUser))
                        .replace('{{PUSH_STATUS}}', htmlEscape(pushStatus))
                        .replace('{{JOB_NAME}}', htmlEscape(env.JOB_NAME))
                        .replace('{{CHANGE_SUMMARY_TITLE}}', htmlEscape(changeSummaryTitle))
                        .replace('{{CHANGE_SUMMARY_STATUS}}', htmlEscape(changeSummaryStatus))
                        .replace('{{CHANGE_ROWS}}', changeRows)
                        .replace('{{BUILD_URL}}', env.BUILD_URL)
                        .replace('{{NOTIFY_TO_CREDENTIAL_ID}}', htmlEscape(params.NOTIFY_TO_CREDENTIAL_ID))

                // Alıcı listesi bir credential'da tutulur (mail listesi de
                // erişim/dağıtım bilgisi sayılır); withCredentials dışında
                // hiçbir noktada params/env içinde açık durmaz.
                withCredentials([
                    string(
                        credentialsId: "${params.NOTIFY_TO_CREDENTIAL_ID}",
                        variable: 'NOTIFY_TO_RAW'
                    )
                ]) {
                    // emailext virgülle ayrılmış adres listesi bekler;
                    // credential içinde "a@x.com;b@x.com" gibi noktalı
                    // virgülle yazılmasına da izin vermek için dönüştürülüyor.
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
