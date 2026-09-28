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
- Cikan nesneler: TABLE, SEQUENCE, VIEW, PACKAGE (spec + body)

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

## Jenkins

`Jenkinsfile`, gercek Jenkins credential ID'leriyle (Oracle DSN, sema
kullanicilari, Bitbucket token) calisacak sekilde hazirlanmistir. Detaylar
icin dosyanin kendisine bakin.

## Guvenlik notlari

- Gercek DB baglanti bilgileri hicbir zaman bu repoya commit edilmez;
  yerel gelistirme icin `.env.local` kullanilir ve `.gitignore` ile korunur.
- Bu repo private'tir.
