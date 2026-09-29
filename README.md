# oracle-db-ddl-sync

Oracle şema DDL'ini `DBMS_METADATA.GET_DDL` ile doğrudan ağ bağlantısı
üzerinden çeker, `gpu-db` reposunun beklediği klasör yapısına yazar ve
(git bilgileri tanımlıysa) commit + push eder.

Mevcut `gpu-db` Jenkins pipeline'ındaki "Oracle sunucusuna SSH ile bağlanıp
uzak script çalıştır" yaklaşımının yerine geçer: artık host'a SSH ile
bağlanıp script koşturmaya gerek yok, bu paket doğrudan Oracle'a bağlanıp
DDL'i kendisi çıkarır.

**Proje sahibi:** Mehmet Karacan (karacan.mehmet@hotmail.com)
**Oluşturulma tarihi:** 29 Eylül 2026

## Kapsam

- **Kaynak:** `GPU_USER` ve `INNOVA_ODI` şemaları (Oracle, `CT_GPU_TESTDB`)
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
export ORACLE_DSN="10.10.10.31:1521/CT_GPU_TESTDB"
export GPU_USER_DB_USER="..." GPU_USER_DB_PASSWORD="..."
export INNOVA_ODI_DB_USER="..." INNOVA_ODI_DB_PASSWORD="..."
export GIT_REPO_URL="..." GIT_USERNAME="..." GIT_PASSWORD="..."

oracle-db-ddl-sync --config config/example.toml --repo-root /path/to/gpu-db-checkout
```

`GIT_REPO_URL` / `GIT_USERNAME` / `GIT_PASSWORD` tanımlı değilse dosyalar
sadece yerel checkout'a yazılır, commit/push adımı hiç çalışmaz.

## Testler

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -v
```

Gerçek Oracle'a ya da gerçek Bitbucket/GitHub'a bağlanmaya gerek yok:
`oracledb` bağımlılığı test sırasında sahte (fake) bir sürümle değiştirilir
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

## Jenkins

`Jenkinsfile`, gerçek Jenkins credential ID'leriyle (Oracle DSN, şema
kullanıcıları, Bitbucket token) çalışacak şekilde hazırlanmıştır. Detaylar
için dosyanın kendisine bakılabilir.

## Güvenlik notları

- Gerçek veritabanı bağlantı bilgileri bu repoya asla commit edilmez;
  yerel geliştirme için `.env.local` kullanılır ve `.gitignore` ile korunur.
- Bu repo private'tır.
