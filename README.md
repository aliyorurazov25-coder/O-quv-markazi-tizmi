# O'quv markazi tizimi

O'quv markazini boshqarish uchun veb-tizim. Uchta panel bor: **Admin**, **O'qituvchi** va **O'quvchi** (shaxsiy kabinet).

## Texnologiyalar

| Qatlam | Texnologiya |
|---|---|
| Til | Python 3.12+ |
| Framework | Django 5.2 LTS (xavfsizlik yangilanishlari 2028-yil apreligacha) |
| Ma'lumotlar bazasi | **Microsoft SQL Server** (asosiy) yoki SQLite (o'rnatishsiz variant) — `.env` dagi `DB_ENGINE` |
| Server | waitress (production WSGI), whitenoise (statik fayllar) |
| Interfeys | Django shablonlari (server tomonida), minimal JavaScript |

## Ishga tushirish

**Eng oson yo'l:** `Ishga tushirish.bat` faylini ikki marta bosing. Birinchi marta u virtual muhit yaratadi va kutubxonalarni o'rnatadi, keyin brauzerda **http://localhost:8000** ni ochadi.

Qo'lda ishga tushirish:

```bash
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python run.py
```

Birinchi ishga tushirishda avtomatik bajariladi:
- `.env` fayli tasodifiy `SECRET_KEY` bilan yaratiladi
- ma'lumotlar bazasi tuziladi, 12 ta standart fan qo'shiladi
- admin yaratiladi: login `admin`, parol `admin123`. **Birinchi kirishda parolni almashtirish majburiy.**

Tizimga **login** va parol bilan kiriladi. Qulaylik uchun login o'rniga email ham yozish mumkin. Email ixtiyoriy.

Barcha sozlamalar `.env` faylida, har birining izohi bor.

## Ma'lumotlar bazasi: SQL Server

Tizim **Microsoft SQL Server** dagi `OquvMarkazi` bazasida ishlaydi (`.env`: `DB_ENGINE=mssql`).

**SSMS orqali ulanish:**
1. SQL Server Management Studio → **Connect** → Database Engine
2. Server name: `localhost` · Authentication: **Windows Authentication**
3. Databases → **OquvMarkazi** → Tables

| Jadval | Nima saqlanadi |
|---|---|
| `accounts_user` | Foydalanuvchilar (admin, o'qituvchi, o'quvchi) |
| `center_subject` / `center_course` / `center_group` | Fanlar / kurslar / guruhlar |
| `center_enrollment` | Guruhga a'zoliklar (narx, qabul va chiqish sanalari) |
| `center_payment` | To'lovlar (bekor qilinganlari ham) |
| `center_attendance` | Davomat |
| `center_auditlog` | Audit jurnali |

Ma'lumotlarni **SSMS'da faqat o'qing** (`SELECT`). O'zgartirishlarni admin panel orqali qiling — aks holda audit
jurnali va qarz hisobi chetlab o'tiladi.

Baza sozlamalari: collation `Latin1_General_100_CI_AS` (katta-kichik harfga sezgir emas), `READ_COMMITTED_SNAPSHOT ON`,
recovery model `SIMPLE`.

**Zaxira nusxa:** `manage.py backup` SQL Server'ning `BACKUP DATABASE` buyrug'i bilan `.bak` fayl yaratadi
(server zaxira papkasida: `C:\Program Files\Microsoft SQL Server\MSSQL17.MSSQLSERVER\MSSQL\Backup\`).
Tiklash: SSMS → Databases → Restore Database → Device → `.bak` fayl.

**SQL login bilan ulanish** (Windows Authentication o'rniga): `.env` da `DB_USER` va `DB_PASSWORD` ni to'ldiring.

**SQL Server bo'lmagan kompyuterda:** `.env` da `DB_ENGINE=sqlite` qiling — baza `data/markaz.sqlite3` faylida bo'ladi.
Eski SQLite bazasi `data/` papkasida arxiv sifatida saqlangan.

## Rollar

**Admin:** statistika, arizalar (chegirma narx bilan qabul qilish), o'quvchilar, guruhlar, fanlar, kurslar, o'qituvchilar, to'lovlar (kvitansiya chop etish, bekor qilish), qarzdorlar, davomat, audit jurnali, CSV/Excel eksport.

**O'qituvchi:** faqat o'z guruhlari, o'quvchilar davomat foizi, davomat belgilash (oxirgi `ATTENDANCE_EDIT_DAYS` kun ichida).

**O'quvchi:** kurslarni fan bo'yicha ko'rish va ariza topshirish, guruhlarim, to'lov hisobi va qarz, davomat tarixi.

Barcha rollar profilni tahrirlay va parolni almashtira oladi.

## Biznes qoidalari

### Qarzdorlik (`center/services/billing.py`)
- Hisob guruh boshlangan sana yoki o'quvchi qabul qilingan sanadan (qaysi biri keyin bo'lsa) boshlanadi. Har oyning shu kunida yangi oylik to'lov muddati keladi.
- **Narx qabul qilingan paytda a'zolikka yoziladi.** Kurs narxi keyin o'zgarsa, mavjud o'quvchilarga ta'sir qilmaydi. Admin qabul qilishda chegirma narx qo'ya oladi.
- Guruhdan chiqqan o'quvchining hisobi to'xtaydi, qarzi saqlanadi. **Qayta qo'shilsa, yangi davr ochiladi va eski qarz yo'qolmaydi.**
- Bitta guruh bo'yicha jami oylar kurs davomiyligidan oshmaydi.
- Ortiqcha to'lov "ortiqcha" sifatida ko'rinadi.

### Ma'lumotlar o'chirilmaydi
- **To'lov** bekor qilinadi (sabab, kim va qachon yoziladi), o'chirilmaydi.
- **O'quvchi** nofaol qilinadi: guruhlardan chiqariladi, tizimga kira olmaydi, tarixi saqlanadi.
- **Guruh** arxivlanadi.
- Bog'liq yozuvlar ma'lumotlar bazasi darajasida `PROTECT` bilan himoyalangan.
- Paneldagi **"O'chirish"** tugmasi faqat tarixi yo'q (xato kiritilgan) kurs, guruh, o'quvchi yoki o'qituvchi uchun ishlaydi. Tarixi bor yozuvni o'chirishga urinilsa, rad etiladi.

### A'zolik holatlari
`Kutilmoqda → Faol / Rad etilgan`, `Faol → Tugatgan`. Boshqa o'tishlarga ruxsat yo'q: masalan, faol a'zolikni "rad etib" qarzni yo'qotib bo'lmaydi.

### Video darslar (har bir fanning o'z video darsligi)
- Admin **Panel → Video darslar** bo'limida har bir fanga YouTube, Vimeo yoki `.mp4/.webm` havolali dars qo'shadi. Darsni butun fanga yoki aniq bir kursga biriktirish mumkin. **Fanlar** jadvalida har bir fanning video darslari soni ko'rinadi.
- O'quvchi **Video darslar** bo'limida o'qiyotgan har bir fanining kutubxonasini ochadi. **Mavzu bo'yicha qidiradi**, masalan "kasrlar" deb yozib, tushunmagan mavzusining videosini topadi.
- Har bir darsni **"O'rgandim"** yoki **"Tushunmadim, qayta ko'raman"** deb belgilaydi. Tushunmagan darslar **Takrorlash ro'yxati**ga tushadi va bosh sahifada eslatma chiqadi.
- Admin har bir dars bo'yicha nechta o'quvchi tushunmaganini ko'radi. Bu mavzuni darsda qayta tushuntirish kerakligini bildiradi.
- O'quvchi faqat **faol a'zo bo'lgan** fan/kurs darslarini ko'radi. Faqat `http(s)` havolalar qabul qilinadi.

### Davomat
Har bir o'quvchi uchun holat (Keldi / Kechikdi / Sababli / Kelmadi) **aniq tanlanishi shart**, standart qiymat yo'q. Kelajak sanaga va guruh boshlanishidan oldingi sanaga davomat qilib bo'lmaydi.

## Xavfsizlik

| Himoya | Tafsilot |
|---|---|
| Parollar | PBKDF2 xesh, kamida 8 belgi, oddiy va faqat raqamli parollar rad etiladi |
| Kirish cheklovi | Faqat **xato** urinishlar sanaladi, kalit (IP + login). Bitta Wi-Fi dagi boshqa foydalanuvchilar bloklanmaydi |
| Sessiyalar | 8 soat, brauzer yopilganda tugaydi. Parol almashtirilganda boshqa qurilmalardagi sessiyalar bekor bo'ladi |
| CSRF, XSS | Django CSRF himoyasi, shablonlarda avtomatik escape, `Content-Security-Policy` (inline skript taqiqlangan) |
| Yo'naltirishlar | `next` parametri faqat shu saytdagi manzilga yo'naltiradi (open redirect himoyasi) |
| Sarlavhalar | `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`; HTTPS rejimida HSTS va secure cookie |
| Maxfiy kalit | `SECRET_KEY` bo'lmasa server **ishga tushmaydi** (standart kalit bilan ishlamaydi) |
| Audit | Kirish, to'lov, bekor qilish, davomat va boshqa amallar o'zgartirib bo'lmaydigan jurnalga yoziladi |
| Bog'liqliklar | Versiyalar `requirements.txt` da qat'iy belgilangan, `pip-audit` bilan tekshiriladi |

## Texnik xizmat

```bash
# Testlar (85 ta; har bir sahifani har bir rol bilan ochib chiqadigan smoke test ham bor; joriy bazada — SQL Server'da test_OquvMarkazi vaqtincha yaratiladi)
.venv\Scripts\python manage.py test

# Sinov uchun demo ma'lumotlar (faqat DEBUG=1 da; zaif parolli demo foydalanuvchilar yaratadi)
.venv\Scripts\python manage.py seed_demo_data

# Zaxira nusxa (server ishlab turganda ham xavfsiz)
.venv\Scripts\python manage.py backup

# Bog'liqliklardagi zaifliklarni tekshirish
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pip_audit -r requirements.txt
```

Zaxira nusxani har kuni avtomatik olish uchun Windows "Task Scheduler" da quyidagi buyruqni rejalashtiring:
`<loyiha>\.venv\Scripts\python.exe <loyiha>\manage.py backup`

Loglar `logs/app.log` faylida (5 MB dan aylanadi, 5 ta fayl saqlanadi).

Texnik zaxira interfeys: `/django-admin/` (faqat superuser uchun).

## Lokal tarmoqda ishlatish

Markazdagi boshqa kompyuterlar ham kirishi uchun `.env` da:

```
HOST=0.0.0.0
ALLOWED_HOSTS=localhost,127.0.0.1,192.168.1.10   # shu kompyuterning IP manzili
```

Windows Firewall'da 8000-portga ruxsat bering. Boshqa kompyuterlardan `http://192.168.1.10:8000` manzili orqali kiriladi.

## Loyiha tuzilmasi

```
config/            Django sozlamalari, URL'lar, CSP middleware
accounts/          Foydalanuvchi modeli (login bilan kirish), kirish cheklovi, profil, parol
center/
  models.py        Fan, Kurs, Guruh, A'zolik, To'lov, Davomat, Audit
  services/        Biznes mantiq: billing (qarz), attendance (davomat), audit
  views/           admin_panel, teacher_panel, student_panel, exports (CSV)
  forms.py         Server tomonida validatsiya
  tests/           Avtomatik testlar
templates/         HTML shablonlar
static/            CSS va JS
run.py             Ishga tushirish skripti
data/              Eski SQLite bazasi — arxiv (git'ga kirmaydi)
backups/           Zaxira nusxalar (git'ga kirmaydi)
eski_versiya_nodejs/  Oldingi Node.js versiyasi (arxiv, kerak bo'lmasa o'chirish mumkin)
```
