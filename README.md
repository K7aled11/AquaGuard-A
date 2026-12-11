# AquaGuard AI — Software Demo

نموذج برمجي أولي لاكتشاف السباحين ومتابعتهم، وتصنيف سلوكهم من الفيديو، ثم إرسال تنبيه UDP عند تأكيد حالة خطر. التشغيل الافتراضي يستخدم الإطار الكامل بدل تكبير كل سبّاح في قصاصة منفصلة؛ هذا الإعداد التقط الحدث المعلّم الوحيد في بياناتنا، لكنه ما زال **تجريبيًا وغير صالح للاعتماد عليه في إنقاذ حقيقي**.

## تشغيل سريع

يتطلب Python 3.10. من PowerShell داخل مجلد المشروع:

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

يشغّل الأمر الأخير كشف الأشخاص وتتبعهم ومصنف السلوك الحقيقي على فيديو آمن قصير مرفق في `samples/pool_demo.mp4`. الفيديو الآمن لا يحتوي حالة غرق، لذلك لا يُتوقع منه إطلاق إنذار.

لتجربة الحدث المعلّم وتشغيل مسار الإنذار:

```powershell
.\.venv\Scripts\python.exe main.py --source samples\labeled_drowning_event.mp4
```

الإعداد الافتراضي المستخدم في الاختبار: YOLO11n للسلوك، وضع `frame`، حجم صورة 1280، ثقة غرق 0.30، وتأكيد زمني 0.4 ثانية. على جهاز التطوير أرسل هذا المقطع 4 حزم `DROWNING` و5 حزم `SUBMERGED`، وكان أول تنبيه بعد نحو 5 ثوانٍ من بداية المقطع. في فيديو `pool_test.mp4` الآمن بطول 28.7 ثانية لم تُرسل حزم غرق أو غمر، مع ظهور 6 ملاحظات مراجعة `Potential Risk`. هذه نتيجة على حدث إيجابي واحد وفيديو آمن واحد فقط؛ لا تمثل دقة أو معدل إنذار كاذب عامًا.

عند أول تشغيل، قد ينزّل Ultralytics وزن كاشف الأشخاص `yolo11s.pt` تلقائيًا. الوزن الصغير لمصنف السلوك موجود في المستودع: `models/aquaguard_behavior_n_video.pt`.

## ما يحتويه التطبيق

- كشف الأشخاص بكاشف YOLO11s وتتبعهم باستخدام BoT-SORT.
- كشف سلوك السباح على الإطار الكامل وربط صندوق السلوك بأقرب صندوق شخص متداخل.
- وضع التوافق `crop` متاح باستخدام `--behavior-mode crop`.
- مرشح HSV للماء، مؤشرات حركة، ومنطق زمني لحالتي `DROWNING` و`SUBMERGED`.
- عرض فيديو مشروح وحفظ سجلات التتبع والتنبيهات بصيغة CSV.
- إرسال JSON عبر UDP بالحقول `status`, `track_id`, `confidence`, `x_norm`, `y_norm`, `timestamp`.
- مصدر فيديو أو كاميرا ويب أو RTSP. كاميرا الويب مثالها `--source 0`.

صفحة `index.html` محاكاة ثلاثية الأبعاد تشرح الفكرة فقط؛ تشغيل النموذج الحقيقي يتم عبر `main.py`.

## الإعدادات

```powershell
# تشغيل وضع القصاصات السابق للمقارنة
.\.venv\Scripts\python.exe main.py --source samples\pool_demo.mp4 --behavior-mode crop

# تغيير حساسية الغرق وزمن التأكيد للتجارب فقط
.\.venv\Scripts\python.exe main.py --source samples\labeled_drowning_event.mp4 --drowning-min-confidence 0.30 --drowning-confirm-seconds 0.4

# تجربة كاميرا ويب لمدة 100 إطار
.\.venv\Scripts\python.exe main.py --source 0 --max-frames 100
```

الافتراضي يرسل UDP إلى `127.0.0.1:5005`، فلا يتصل بمحركات ESP32. لاختبار الاتصال على الشبكة المحلية:

```powershell
$env:AQUAGUARD_ESP32_IP = "192.168.1.50"
$env:AQUAGUARD_ESP32_PORT = "5005"
.\.venv\Scripts\python.exe main.py --source samples\labeled_drowning_event.mp4
```

اختبر المحركات واتجاهها والاتصال على طاولة الاختبار أولًا. النموذج لا يضمن اكتشاف الغرق، ولا يجوز اعتباره وسيلة السلامة الوحيدة.

## النموذج والنتائج

الوزن المرفق YOLO11n حجمه نحو 5.5 MB. على اختبار صور Roboflow (747 صورة) حقق Precision 81.90% وRecall 73.70% وmAP@50 81.30%. على 1,190 إطار فيديو محجوز من مصدر واحد حقق mAP@50 قدره 18.50%، واستدعاء صندوق الغرق 36.1%. هذه مقاييس صناديق على صور وليست دقة نظام الإنذار الزمني. راجع [تقرير التقييم](docs/model-evaluation.md) و[تقرير ما قبل العتاد](docs/software-milestone-pre-hardware.md).

العينة الإيجابية مقتطف 39.7 ثانية من الفيديو المعلّم `9uJazpj9xPw` (من 42.93 إلى 82.60 ثانية). تُستخدم لإعادة تشغيل تجربة برمجية فقط؛ لا تكفي وحدها لإثبات السلامة أو الأداء العام. العينة الآمنة القصيرة مأخوذة من `pool_test.mp4`.

## فحوصات البرمجيات

```powershell
.\.venv\Scripts\python.exe test_tracking_cues.py
.\.venv\Scripts\python.exe test_risk_monitor.py
.\.venv\Scripts\python.exe test_risk_engine.py
.\.venv\Scripts\python.exe tools\test_udp_telemetry.py
.\.venv\Scripts\python.exe tools\test_firmware_contract.py
```

فحص عقد ESP32 الأخير يتحقق ساكنًا من تطابق عتبة الثقة مع إعداد Python ووجود مهلة توقف المحركات؛ لا يغني عن ترجمة البرنامج الثابت وتجربة اللوحة.

## ESP32

الـsketch الجاهز للفتح في Arduino IDE موجود في `firmware/esp32_rescue_buoy/esp32_rescue_buoy.ino`. يستقبل رسائل UDP على المنفذ 5005، ويرد بإقرار ACK يتضمن عنوانه. الإرسال الافتراضي broadcast فلا يحتاج عنوان IP ثابتًا، وتظهر حالة الإرسال أو ACK/timeout على الفيديو. حد الثقة 0.30. التوجيه يستخدم `x_norm` لليسار/اليمين/الأمام؛ لا يحسب مسافة أو مسارًا مكانيًا.

النسخة الحالية تستخدم GPIO13 وGPIO14 كتمكين للمضختين عبر L298N، وGPIO4 لفلاش الإنذار. اتجاه مداخل L298N يجب تثبيته للأمام وإزالة قفزات ENA/ENB؛ الكود لا يحتوي أمر عكس. استخدم إعداد Wi-Fi المحلي `secrets.h` المنسوخ من `firmware/esp32_rescue_buoy/secrets.h.example`، ولا ترفع الملف المحلي إلى Git. تعليمات التوصيل واختبار المضخات موجودة في [دليل إعداد العتاد](docs/HARDWARE_SETUP.md). اختبار المضخات القصير يتطلب تشغيل `test_esp32_udp.py --activate` والتأكيد اليدوي.

تم compile بنجاح للوحة `esp32:esp32:esp32cam`؛ استهلاك البرنامج 917,456 بايت Flash (29%) و47,448 بايت RAM (14%). واختُبر UDP broadcast وACK بمحاكاة localhost. **لم يتم رفع الفيرموير إلى اللوحة أو توصيل المضخات فعليًا**؛ يلزم تأكيد ACK وتجربة المضخات على تجميعتكم قبل عرض الحركة.
