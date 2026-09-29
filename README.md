# oracle-db-ddl-sync

Oracle sema DDL'ini `DBMS_METADATA.GET_DDL` ile dogrudan network baglantisi
uzerinden ceker, `gpu-db` reposunun beklenen dizin yapisina yazar ve
(git credential'lari taniмliysa) commit + push eder.

Mevcut `gpu-db` Jenkins pipeline'indaki SSH + uzak shell script yaklasiminin
yerine gecer: artik Oracle host'una SSH ile baglanip script calistirmaya
gerek yok, bu paket dogrudan Oracle'a baglanip DDL'i cikartir.

**Proje sahibi:** Mehmet Karacan (karacan.mehmet@hotmail.com)
**Olusturulma tarihi:** 29 Eylul 2026

## Kapsam

- Kaynak: `GPU_USER` ve `INNOVA_ODI` semalari (Oracle, `CT_GPU_TESTDB`)
- Hedef: `gpu-db` reposu, `gpu_user/` ve `innova_odi/` dizinleri
- Cikan nesne tipleri: TABLE, SEQUENCE, VIEW, INDEX, TRIGGER, PROCEDURE,
  FUNCTION, SYNONYM, MATERIALIZED VIEW, MATERIALIZED VIEW LOG, PACKAGE
  (spec+body), TYPE (spec+body), COMMENT (tablo/view/mview), GRANT
  (nesne uzerindeki yetkiler)
- Bilerek disarida birakilanlar: USER, ROLE, PROFILE, TABLESPACE, DB LINK,
  scheduler JOB/PROGRAM/CHAIN, DIRECTORY, AUDIT POLICY -- bunlar sema DDL'i
  degil, instance-genelinde veya secret tasiyabilecek metadata
- Oracle'in kendi urettigi sistem nesneleri filtrelenir: `BIN$...`
  (recycle bin), `ISEQ$$_...` (identity sequence), `MLOG$_...`/`RUPD$_...`
  (mview log storage), `SYS_IOT_OVER_...`, `SYS_IL...`, `SYS_FBA_HIST_...`,
  `SYS_TEMP_FBT`

### Dizin yapisi (her sema icin `<output_dir>/` altinda)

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
Comments/<ad>.sql              # COMMENT ON TABLE/COLUMN, VIEW veya MVIEW
Grants/<ad>.sql                # OBJECT_GRANT dependent DDL
Packages/<ad>.sql              # spec + body TEK dosyada birlikte
Types/<ad>.sql                 # spec + body TEK dosyada birlikte
_NO_OBJECTS_EXTRACTED.txt      # sadece sema gercekten bombossa olusur
```

Not: Oracle'da TABLE/VIEW/SEQUENCE/SYNONYM isim alani ile
PROCEDURE/FUNCTION/PACKAGE/TYPE isim alani ayridir; ayni ada sahip iki farkli
nesne `Grants/<ad>.sql` gibi ayni dosyaya dusebilir. Bu durumda dosya
uzerine yazilmaz, icerikler birlestirilir.

## Kurulum

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
```

## Calistirma

Config dosyasi (`config/example.toml`) hicbir secret icermez; her deger bir
environment variable adi tasir, gercek deger o env variable'dan okunur.

```bash
export ORACLE_DSN="10.10.10.31:1521/CT_GPU_TESTDB"
export GPU_USER_DB_USER="..." GPU_USER_DB_PASSWORD="..."
export INNOVA_ODI_DB_USER="..." INNOVA_ODI_DB_PASSWORD="..."
export GIT_REPO_URL="..." GIT_USERNAME="..." GIT_PASSWORD="..."

oracle-db-ddl-sync --config config/example.toml --repo-root /path/to/gpu-db-checkout
```

Git bilgileri (`GIT_REPO_URL`/`GIT_USERNAME`/`GIT_PASSWORD`) tanimli degilse
dosyalar sadece yerel checkout'a yazilir, commit/push atlanir.

## Testler

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -v
```

Gercek Oracle veya gercek Bitbucket/GitHub erisimi gerekmez: `oracledb`
bagimliligi test icin sahte (fake) bir surumle degistirilir
(`tests/conftest.py`), git testleri ise gercek yerel git ile calisir
(gecici bare remote + checkout, `tests/test_git_sync.py`).

| Dosya | Kapsam |
|---|---|
| `tests/test_config.py` | TOML + env variable yukleme, eksik/bos credential hatalari |
| `tests/test_oracle_client.py` | Her nesne tipi, sistem nesnesi filtreleme, comment/grant kurallari |
| `tests/test_writer.py` | Dosya/klasor yerlesimi, CRLF, bos sema, isim catismasi |
| `tests/test_git_sync.py` | Gercek git ile commit/push, credential sizintisi, push reddi |
| `tests/test_cli.py` | `run()`/`main()` orkestrasyonu, hata durumunda temiz cikis |
| `tests/test_end_to_end_simulation.py` | Uctan uca gercekci bir sema simulasyonu |

## Jenkins

`Jenkinsfile`, gercek Jenkins credential ID'leriyle (Oracle DSN, sema
kullanicilari, Bitbucket token) calisacak sekilde hazirlanmistir. Detaylar
icin dosyanin kendisine bakin.

## Guvenlik notlari

- Gercek DB baglanti bilgileri hicbir zaman bu repoya commit edilmez;
  yerel gelistirme icin `.env.local` kullanilir ve `.gitignore` ile korunur.
- Bu repo private'tir.
