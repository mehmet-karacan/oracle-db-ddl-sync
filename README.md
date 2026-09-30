# oracle-db-ddl-sync

Oracle şema DDL'ini `DBMS_METADATA.GET_DDL` üzerinden doğrudan bir ağ
bağlantısıyla çıkarır, hedef reponun beklediği klasör yapısına yazar ve
(git bilgileri tanımlıysa) commit + push eder.

**Proje Sorumlusu:** Mehmet Karacan (`mkaracan@innova.com.tr`)

## Arka plan ve amaç

Bazı Jenkins pipeline'ları, bir Oracle şemasının DDL'ini almak için
DB sunucusuna SSH ile bağlanıp orada duran shell script'leri çalıştırıyor,
sonucu `scp` ile geri çekiyor. Bu proje aynı işi, sunucuya SSH ile
girmeden, doğrudan Oracle'a bağlanıp `DBMS_METADATA` çağırarak yapan
bağımsız, **tekrar kullanılabilir** bir CLI + Jenkins job şablonudur.

Kod hiçbir şemaya, repoya veya kuruma özgü bilgi içermez. Hangi Oracle
şemasına bağlanacağını, DDL'in hangi git reposuna yazılacağını, hangi
credential'ların kullanılacağını hep Jenkins build parametrelerinden okur.
Bu README boyunca `GPU_USER`/`INNOVA_ODI` şemaları ve `gpu-db` reposu
**örnek** olarak geçer; kendi DB'niz ve reposunuz için aynı adımları kendi
isimlerinizle tekrarlarsınız.

Mevcut bir DB senkronizasyon job'una hiçbir stage eklenmez, davranışı
değiştirilmez; bu tamamen ayrı, kendi zamanlamasıyla çalışan bağımsız bir
Jenkins job'udur.

## Mimari

![Mimari](docs/architecture.png)

Diyagramın düzenlenebilir kaynağı: [`docs/architecture.excalidraw`](docs/architecture.excalidraw)
(https://excalidraw.com adresine sürükleyip bırakarak açabilirsiniz).

## Kapsam

- **Çekilen nesne tipleri:** Tablo, Sequence, View, Index, Trigger,
  Procedure, Function, Synonym, Materialized View, Materialized View Log,
  Package (spec+body), Type (spec+body), Comment (tablo/view/mview
  yorumları), Grant (nesne üzerindeki yetkiler)
- **Bilerek dışarıda bırakılanlar:** User, Role, Profile, Tablespace,
  DB Link, scheduler Job/Program/Chain, Directory, Audit Policy (bunlar
  şemanın DDL'i değil, instance genelini ilgilendiren veya şifre/secret
  taşıyabilecek metadata)
- **Otomatik filtrelenen sistem nesneleri:** `BIN$...` (recycle bin),
  `ISEQ$$_...` (identity sequence), `MLOG$_...` / `RUPD$_...` (materialized
  view log'un kendi saklama tablosu), `SYS_IOT_OVER_...`, `SYS_IL...`,
  `SYS_FBA_HIST_...`, `SYS_TEMP_FBT` (bunlar Oracle'ın kendi ürettiği
  nesneler, gerçek uygulama DDL'i değil)

### Klasör yapısı

Her şema kendi `<output_dir>/` klasörüne yazılır (örnek: `gpu_user/`,
`innova_odi/`):

```text
Tables/<ad>.sql
Sequences/<ad>.sql
Views/<ad>.sql
Indexes/<ad>.sql
Triggers/<ad>.sql
Procedures/<ad>.sql
Functions/<ad>.sql
Synonyms/<ad>.sql
MaterializedViews/<ad>.sql
MaterializedViewLogs/<ad>.sql
Comments/<ad>.sql              # COMMENT ON TABLE/COLUMN, VIEW ya da MVIEW
Grants/<ad>.sql                # nesne üzerindeki yetkiler
Packages/<ad>.sql              # spec + body TEK dosyada birlikte
Types/<ad>.sql                 # spec + body TEK dosyada birlikte
_NO_OBJECTS_EXTRACTED.txt      # sadece şema gerçekten bomboşsa oluşur
```

> **Not:** Oracle'da tablo/view/sequence/synonym isim alanı ile
> procedure/function/package/type isim alanı birbirinden ayrıdır; aynı ada
> sahip iki farklı nesne (örneğin bir tablo ve bir prosedür) `Grants/<ad>.sql`
> gibi aynı dosyaya düşebilir. Bu durumda dosyanın üzerine yazılmaz,
> içerikler tek dosyada birleştirilir.

## Kendi DB'niz için nasıl kullanılır

Aşağıdaki adımlar, kendi Oracle şemanız ve kendi hedef reponuz için bu
projeyi hiç kod değiştirmeden nasıl devreye alacağınızı anlatır. Örnek
olarak `GPU_USER`/`INNOVA_ODI` şemaları ve `gpu-db` reposu kullanılmıştır;
siz kendi isimlerinizi yazarsınız.

### 1. Hedef repo

DDL dosyalarının yazılıp push edileceği bir git reposu açın (bizim
örneğimizde `gpu-db`). Bu proje o repoya commit/push atacaktır; repo
zaten var olmalı ve bir kullanıcının o repoya yazma yetkisi olmalıdır.

### 2. Jenkins credential'larını oluşturun

`Jenkins > Credentials` altında, kendi bilgilerinizle aşağıdaki türde
credential'lar oluşturun (ID ve açıklama tamamen sizin seçiminizdir,
örnekler bizim kurulumumuzdan):

| Örnek ID | Kind | Ne içerir |
|---|---|---|
| `<proje>-gpu-user-db` | Username with password | Birinci şemanızın (örn. `GPU_USER`) DB kullanıcı adı/şifresi |
| `<proje>-innova-odi-db` | Username with password | İkinci şemanızın (örn. `INNOVA_ODI`) DB kullanıcı adı/şifresi |
| `<proje>-oracle-dsn` | Secret text | Oracle bağlantı dizesi (`host:port/service_name`) |
| `<proje>-http-token` | Username with password | Hedef reponuza (örn. `gpu-db`) yazma yetkili git kullanıcı adı/token'ı |
| `<proje>-notify-to` | Secret text | Build sonuç mailinin gönderileceği adres(ler) |

Aynı ekranın nasıl göründüğüne dair örnek (bizim kurulumumuzdan, gerçek
değerler gizli):

```text
ID                              Kind                    Description
<proje>-gpu-user-db             Username with password  GPU_USER şema DB erişim bilgisi
<proje>-innova-odi-db           Username with password  INNOVA_ODI şema DB erişim bilgisi
<proje>-oracle-dsn              Secret text             Oracle DSN
<proje>-http-token              Username with password  Hedef repo push erişimi
<proje>-notify-to               Secret text             Mail alıcı listesi
```

### 3. Yeni bir Jenkins job açın

- **New Item → Pipeline**
- **Pipeline → Definition:** *Pipeline script from SCM*
- **SCM:** Git, bu reponun URL'i
- **Script Path:** `Jenkinsfile` (varsayılan)
- Save

### 4. Build parametrelerini doldurun

İlk "Build Now" sonrası job **"Build with Parameters"** haline gelir.
Aşağıdaki tüm parametreler bir form olarak karşınıza çıkar; credential
alanları **dropdown'dur**: 2. adımda oluşturduğunuz credential'ları
listeden seçersiniz, elle ID yazmazsınız.

| Parametre | Tür | Ne için |
|---|---|---|
| `GIT_REPO_NAME` | metin | Hedef reponun görüntülenen adı (raporda/mailde) |
| `GIT_BRANCH` | metin | Push edilecek hedef branch |
| `GIT_REPO_URL` | metin | DDL'in yazılacağı git reposu |
| `BITBUCKET_CREDENTIAL_ID` | credential (Username with password) | Hedef repoya yazma yetkisi |
| `ORACLE_DSN_CREDENTIAL_ID` | credential (Secret text) | Oracle bağlantı dizesi |
| `GPU_USER_DB_CREDENTIAL_ID` | credential (Username with password) | Birinci şema erişimi |
| `INNOVA_ODI_DB_CREDENTIAL_ID` | credential (Username with password) | İkinci şema erişimi |
| `CONFIG_PATH` | metin | CLI config dosyası yolu (bkz. aşağı) |
| `NOTIFY_TO_CREDENTIAL_ID` | credential (Secret text) | Build sonuç mailinin alıcı listesi |
| `MAIL_TEMPLATE_PATH` | metin | Mail HTML şablonu yolu |

Formu doldurup **Build**'e basmanız yeterli. Sonraki çalışmalar cron ile
otomatik, aynı parametrelerle tekrarlanır.

### 5. Farklı şema/klasör isimleri istiyorsanız

`config/example.toml` dosyası şema adlarını, çıktı klasör isimlerini ve
hangi environment değişkeninin hangi credential'a karşılık geldiğini
tanımlar. Kendi şemalarınız için bu dosyanın bir kopyasını (örn.
`config/benim-projem.toml`) oluşturup `CONFIG_PATH` parametresinde
gösterin; Python koduna hiç dokunmadan farklı şema sayısı/isimleri
kullanabilirsiniz.

### 6. Farklı bir mail tasarımı istiyorsanız

Mail gövdesi `templates/mail_report.html` dosyasından üretilir. Kendi
görsel tasarımınızı isteyen ekip kendi HTML dosyasını ekleyip
`MAIL_TEMPLATE_PATH` parametresiyle gösterir; Jenkinsfile mantığına hiç
dokunulmaz. Şablonun kullandığı `{{PLACEHOLDER}}` yer tutucuları için
dosyanın başındaki yorum satırlarına bakın.

## Kurulum (yerel geliştirme)

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
```

## Yerelde çalıştırma

`config/example.toml` içinde hiçbir şifre/secret bulunmaz; her alan gerçek
değerin okunacağı bir environment variable adını taşır.

```bash
export ORACLE_DSN="host:port/service_name"
export GPU_USER_DB_USER="..." GPU_USER_DB_PASSWORD="..."
export INNOVA_ODI_DB_USER="..." INNOVA_ODI_DB_PASSWORD="..."
export GIT_REPO_URL="..." GIT_USERNAME="..." GIT_PASSWORD="..."

oracle-db-ddl-sync --config config/example.toml --repo-root /path/to/hedef-repo-checkout
```

`GIT_REPO_URL` / `GIT_USERNAME` / `GIT_PASSWORD` tanımlı değilse dosyalar
sadece yerel checkout'a yazılır, commit/push adımı hiç çalışmaz.

## Testler

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -v
```

Gerçek Oracle'a ya da gerçek Bitbucket'a bağlanmaya gerek yok: `oracledb`
bağımlılığı test sırasında sahte (fake) bir sürümle değiştirilir
(`tests/conftest.py`), git testleri ise gerçek yerel git ile çalışır
(geçici bir "bare" remote + checkout kullanılır, bkz. `tests/test_git_sync.py`).

| Dosya | Neyi test eder |
|---|---|
| `tests/test_config.py` | TOML + environment variable yükleme, eksik/boş credential hataları |
| `tests/test_oracle_client.py` | Her nesne tipi, sistem nesnesi filtreleme, comment/grant kuralları |
| `tests/test_writer.py` | Dosya/klasör yerleşimi, satır sonu (CRLF), boş şema, isim çakışması |
| `tests/test_git_sync.py` | Gerçek git ile commit/push, credential sızıntısı, push reddi |
| `tests/test_cli.py` | `run()`/`main()` akışı, hata durumunda temiz çıkış |
| `tests/test_end_to_end_simulation.py` | Uçtan uca gerçekçi bir şema simülasyonu |

## Güvenlik notları

- Gerçek veritabanı bağlantı bilgileri bu repoya asla commit edilmez;
  yerel geliştirme için `.env.local` kullanılır ve `.gitignore` ile korunur.
- Jenkins credential'ları (DB şifreleri, git push token'ı, mail listesi)
  koddan tamamen ayrı, Jenkins'in kendi credential store'unda tutulur ve
  build parametrelerinde dropdown olarak seçilir, elle ID yazılmaz.
