# AquaGuard AI — Software Milestone (Pre-Hardware)

نموذج أولي يراقب فيديو المسبح، يكتشف الأشخاص ويتتبعهم، يصنّف السلوك، ثم يرسل إنذار UDP عند تأكيد حالة خطر. هذا الإصدار جاهز لعرض البرمجيات والربط المبدئي؛ **نتائج الفيديو الحالية لا تثبت موثوقية كشف الغرق ولا تسمح باستخدامه كنظام سلامة مستقل**.

## ما يعمل الآن

- كاشف أشخاص YOLO مع تتبع BoT-SORT.
- مصنف سلوك AquaGuard على قصاصات الأشخاص مع سياق الماء.
- تعويض تقريبي لحركة الكاميرا، ومرشح لون HSV لتقليل تصنيف الأشخاص خارج الماء كغرق.
- مراقبة زمنية للحالة، ومؤشرات حركة/تذبذب مساعدة، وحارس اختفاء يثبت الإنذار في إحداثيات آخر ظهور.
- عرض نافذة فيديو، وكتابة فيديو مشروح وملفي CSV للتتبع والتنبيهات.
- إدخال ملف أو كاميرا ويب أو عنوان RTSP؛ مصدر الكاميرا يستخدم أحدث إطار لتجنب التأخر، وينتظر حتى 6 ثوانٍ من فشل القراءة المتكرر قبل إنهاء الالتقاط.
- اختيار وزن كاشف الأشخاص عبر `--person-model` أو `AQUAGUARD_PERSON_MODEL` لتسهيل تبديله بنموذج أخف.
- ضبط دقة إدخال مصنف السلوك للتجربة عبر `--behavior-image-size` أو `AQUAGUARD_BEHAVIOR_IMAGE_SIZE`؛ القيمة الافتراضية 192 وتحتاج المعايرة على الجهاز المستهدف.
- إرسال JSON عبر UDP بحقول **status**, **track_id**, **confidence**, **x_norm**, **y_norm**, **timestamp**.

### العرض التفاعلي

الملف **index.html** محاكاة ثلاثية الأبعاد تفاعلية لشرح الفكرة والتوقيت. أزرار السيناريو تحرّك عناصر افتراضية داخل المتصفح؛ الصفحة لا تشغّل نموذج الرؤية ولا تتصل بـESP32. تشغيل النموذج الحقيقي يتم من **main.py**.

وزن مصنف السلوك الافتراضي المرفق هو **models/aquaguard_behavior_n_video.pt** (YOLO11n، نحو 5.5 MB)، والمدرّب على بيانات الصور مع إطارات فيديو منقّحة. وزن **runs/detect/train-5/weights/best.pt** محفوظ كخط أساس للمقارنة. المرشح حسّن mAP على إطارات الفيديو المحجوزة، لكنه لم يطلق إنذارًا مؤكدًا في الحدث المعلّم الوحيد؛ راجع تقرير التقييم قبل تفسير النتائج.

## التثبيت والتشغيل

من PowerShell في جذر المشروع:

~~~powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
~~~

تشغيل العرض الحقيقي مباشرة على فيديو مسبح قصير مرفق بالمستودع (5 ثوانٍ):

~~~powershell
.\.venv\Scripts\python.exe main.py
~~~

يشغّل هذا مسار الرؤية الحقيقي على `samples/pool_demo.mp4`، ويحمّل أوزان كاشف الأشخاص ومصنف السلوك المرفقة بالمستودع. اضغط **Q** أو **ESC** للإيقاف. لتجربة فيديو آخر استخدم `--source path\to\video.mp4`، أو كاميرا ويب باستخدام `--source 0`.

تشغيل فيديو آخر وحفظ نسخة مشروحة باستخدام الوزن الافتراضي:

~~~powershell
.\.venv\Scripts\python.exe main.py --source path\to\video.mp4
~~~

تبديل وزن كاشف الأشخاص (بعد تجهيز وزن مناسب):

~~~powershell
.\.venv\Scripts\python.exe main.py --source datasets\pool_videos\normal\pool_test.mp4 --person-model path\to\person_detector.pt
~~~

اضغط **Q** أو **ESC** للإيقاف. المخرجات الافتراضية تحفظ تحت **outputs/** باسم المصدر: فيديو مشروح، وملف **_tracks.csv**، وملف **_alerts.csv**. يمكن تشغيل المعالجة بلا نافذة باستخدام **--no-window**.

## كاميرا ويب وRTSP

اختبار قصير لكاميرا الويب:

~~~powershell
.\.venv\Scripts\python.exe main.py --source 0 --max-frames 100
~~~

تشغيل الكاميرا حتى الإيقاف بـ **Q** أو **ESC**:

~~~powershell
.\.venv\Scripts\python.exe main.py --source 0
~~~

يمكن تغيير وزن كاشف الأشخاص الافتراضي قبل التشغيل:

~~~powershell
$env:AQUAGUARD_PERSON_MODEL = "path\to\person_detector.pt"
~~~

تشغيل RTSP:

~~~powershell
.\.venv\Scripts\python.exe main.py --source "rtsp://USER:PASSWORD@CAMERA_IP:554/stream"
~~~

تحققنا من كاميرا الويب محليًا. لم يتوفر عنوان RTSP صالح للاختبار، لذلك يلزم اختباره على كاميرا الشبكة نفسها.

## اختبار كل الفيديوهات

ينشئ تدقيق الملفات بيانًا CSV وصورة مراجعة تشمل فيديوهات **datasets/** و**outputs/**:

~~~powershell
.\.venv\Scripts\python.exe tools\audit_workspace_videos.py
.\.venv\Scripts\python.exe tools\create_workspace_video_review_sheet.py
~~~

تشغيل اختبار الفيديوهات المصدرية على النموذج الافتراضي بمعدل أخذ عينات 5 إطارات/ثانية:

~~~powershell
.\.venv\Scripts\python.exe tools\benchmark_workspace_videos.py --model runs\detect\train-5\weights\best.pt --sample-fps 5 --output-dir outputs\benchmark_train5 --report outputs\workspace_video_benchmark_train5.csv
~~~

تنتج العملية فيديو مشروحًا وملفي تتبع/إنذار لكل مقطع داخل مجلد النتائج، وملخصًا واحدًا للمقاطع كلها. الملفات المشروحة الموجودة في **outputs/** تُسجّل في الجرد وتُراجع بصريًا ولا يعاد إدخالها للنموذج، لأن المربعات والنص المحروق داخل الفيديو قد يلوّث الكشف.

## اختبار UDP وربط ESP32

اختبار الكمبيوتر المحلي يشغّل **udp_listener.py** ويرسل إليه رسالتي **DROWNING** و**SUBMERGED** من كود الإرسال الفعلي:

~~~powershell
.\.venv\Scripts\python.exe tools\test_udp_telemetry.py
~~~

للاستماع يدويًا أثناء تشغيل النظام:

~~~powershell
.\.venv\Scripts\python.exe udp_listener.py 5005 --host 0.0.0.0
~~~

اضبط عنوان ESP32 من PowerShell قبل تشغيل Python. يجب أن يكون الكمبيوتر والمتحكم على شبكة Wi-Fi المحلية نفسها:

~~~powershell
$env:AQUAGUARD_ESP32_IP = "192.168.1.50"
$env:AQUAGUARD_ESP32_PORT = "5005"
.\.venv\Scripts\python.exe main.py --source datasets\pool_videos\normal\pool_test.mp4
~~~

الملف **esp32_rescue_buoy.ino** يستقبل JSON نفسه على UDP/5005، ويستخدم **x_norm** للتوجيه التفاضلي عبر L298N، ويشغّل LED والجرس في حالتي **DROWNING** و**SUBMERGED**. يتطلب مكتبة **ArduinoJson 7.x**. غيّر **YOUR_WIFI_SSID** و**YOUR_WIFI_PASSWORD** وتحقق من أطراف المحركات واتجاهها قبل البرمجة.

اختبار UDP بين عمليتي الكمبيوتر نجح للرسالتين ولكل حقول المخطط. لم تتوفر لوحة ESP32 أو محركات أو بيئة Arduino CLI للاختبار أو البرمجة الفعلية؛ لذلك لا تُعتبر الدائرة أو العوامة مجرّبة.

## اختبار الكود ونتائج النموذج

~~~powershell
.\.venv\Scripts\python.exe test_risk_monitor.py
.\.venv\Scripts\python.exe test_tracking_cues.py
.\.venv\Scripts\python.exe test_risk_engine.py
.\.venv\Scripts\python.exe tools\test_udp_telemetry.py
~~~

هذه الاختبارات تتحقق من منطق اصطناعي وعقد UDP. راجع [تقرير تقييم الفيديو](docs/model-evaluation.md) و[تقرير مرحلة ما قبل العتاد](docs/software-milestone-pre-hardware.md) للأرقام والقيود. لم تتوفر بيانات حقيقة أرضية لكل المقاطع؛ لهذا لا نعلن دقة أو استدعاء عامًا للغرق. تجربة خفض عتبة الغرق إلى 0.30 أنتجت إنذارات مؤكدة في فيديو المسبح الآمن ولم تؤكد المقطع الإيجابي المعلّم، لذلك الإعداد الافتراضي يبقى 0.72.

المجلد **final/** وملفات **archive/** تحتوي نسخًا تاريخية لا تدخل في التشغيل الحالي. محلل CSV القديم محفوظ في **tools/legacy_csv_risk_engine.py**؛ محرك المخاطر النشط موحد عبر **risk_engine.py** و**aquaguard/risk_monitor.py**.
