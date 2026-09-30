# oracle-db-ddl-sync

Oracle şema DDL'ini `DBMS_METADATA.GET_DDL` üzerinden doğrudan bir ağ
bağlantısıyla çıkarır, hedef repo'nun beklediği klasör yapısına yazar ve
(git bilgileri tanımlıysa) commit + push eder.

**Maintainer:** Mehmet Karacan (`mkaracan@innova.com.tr`)

## Arka plan ve amaç

Mevcut `gpu-db` Jenkins pipeline'ı, `GPU_USER` ve `INNOVA_ODI` şemalarının
DDL'ini almak için Oracle sunucusuna (`10.10.10.39`) SSH ile bağlanıp orada
duran shell script'leri çalıştırıyor, sonucu `scp` ile geri çekiyordu. Bu
proje aynı işi, sunucuya SSH ile girmeden, doğrudan Oracle'a bağlanıp
`DBMS_METADATA` çağırarak yapan bağımsız bir CLI + Jenkins job'udur.

Mevcut `gpu-db` senkronizasyon job'una hiçbir stage eklenmez, davranışı
değiştirilmez; bu tamamen ayrı, kendi zamanlamasıyla (mevcut job'dan 10
dakika sonra) çalışan bağımsız bir iştir.

## Kapsam

- **Kaynak:** `GPU_USER` ve `INNOVA_ODI` şemaları (Oracle)
- **Hedef:** `gpu-db` reposu, `gpu_user/` ve `innova_odi/` klasörleri
- **Çekilen nesne tipleri:** Tablo, Sequence, View, Index, Trigger,
  Procedure, Function, Synonym, Materialized View, Materialized View Log,
  Package (spec+body), Type (spec+body), Comment (tablo/view/mview
  yorumları), Grant (nesne üzerindeki yetkiler)
- **Bilerek dışarıda bırakılanlar:** User, Role, Profile, Tablespace,
  DB Link, scheduler Job/Program/Chain, Directory, Audit Policy — bunlar
  şemanın DDL'i değil, instance genelini ilgilendiren veya şifre/secret
  taşıyabilecek metadata
- **Otomatik filtrelenen sistem nesneleri:** `BIN$...` (recycle bin),
  `ISEQ$$_...` (identity sequence), `MLOG$_...` / `RUPD$_...` (materialized
  view log'un kendi saklama tablosu), `SYS_IOT_OVER_...`, `SYS_IL...`,
  `SYS_FBA_HIST_...`, `SYS_TEMP_FBT` — bunlar Oracle'ın kendi ürettiği
  nesneler, gerçek uygulama DDL'i değil

### Klasör yapısı

Her şema için `<output_dir>/` altında:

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

## Kurulum

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
```

## Çalıştırma

`config/example.toml` içinde hiçbir şifre/secret bulunmaz; her alan gerçek
değerin okunacağı bir environment variable adını taşır.

```bash
export ORACLE_DSN="host:port/service_name"
export GPU_USER_DB_USER="..." GPU_USER_DB_PASSWORD="..."
export INNOVA_ODI_DB_USER="..." INNOVA_ODI_DB_PASSWORD="..."
export GIT_REPO_URL="..." GIT_USERNAME="..." GIT_PASSWORD="..."

oracle-db-ddl-sync --config config/example.toml --repo-root /path/to/gpu-db-checkout
```

`GIT_REPO_URL` / `GIT_USERNAME` / `GIT_PASSWORD` tanımlı değilse dosyalar
sadece yerel checkout'a yazılır, commit/push adımı hiç çalışmaz.

## Jenkins

`Jenkinsfile` tamamen parametriktir — repo URL/branch, tüm credential ID'leri
(Oracle DSN, iki şema kullanıcısı, Bitbucket push token'ı, mail alıcı
listesi) ve config/şablon dosyası yolu birer build parametresidir; kod
içinde hiçbir kimlik bilgisi veya organizasyona özgü değer gömülü değildir.

| Parametre | Tür | Açıklama |
|---|---|---|
| `GIT_REPO_NAME` | metin | Hedef reponun görüntülenen adı (raporda/mailde) |
| `GIT_BRANCH` | metin | Push edilecek hedef branch |
| `GIT_REPO_URL` | metin | DDL'in yazılacağı git reposu |
| `BITBUCKET_CREDENTIAL_ID` | credential (Username with password) | Hedef repoya yazma yetkisi |
| `ORACLE_DSN_CREDENTIAL_ID` | credential (Secret text) | Oracle bağlantı dizesi |
| `GPU_USER_DB_CREDENTIAL_ID` | credential (Username with password) | Birinci şema erişimi |
| `INNOVA_ODI_DB_CREDENTIAL_ID` | credential (Username with password) | İkinci şema erişimi |
| `CONFIG_PATH` | metin | CLI config dosyası yolu |
| `NOTIFY_TO_CREDENTIAL_ID` | credential (Secret text) | Build sonuç mailinin alıcı listesi |
| `MAIL_TEMPLATE_PATH` | metin | Mail HTML şablonu yolu (bkz. aşağı) |

Başka bir ekip bu job'u kendi hedef reposu için kullanmak isterse: kendi
credential'larını Jenkins'te oluşturur, yukarıdaki parametreleri kendi
ID/değerleriyle doldurur — `Jenkinsfile`'a hiç dokunmaz.

### Mail raporu

Build sonucu, `templates/mail_report.html` şablonundan üretilen HTML bir
mail ile raporlanır (durum rozeti, build metrikleri, değişen dosya tablosu).
Şablon koddan ayrıdır: farklı bir görsel tasarım isteyen ekip kendi HTML
dosyasını ekleyip `MAIL_TEMPLATE_PATH` parametresiyle gösterir.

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
- Jenkins credential'ları (Oracle şifreleri, git push token'ı, mail listesi)
  koddan tamamen ayrı, Jenkins'in kendi credential store'unda tutulur.
- Bu repo private'tır.
