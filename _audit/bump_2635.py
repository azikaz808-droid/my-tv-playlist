import sys

p = r'D:\AI\DeepSeek\mytvbox\launcher_repo\app\build.gradle.kts'
with open(p, 'rb') as f:
    b = f.read()

before = b
b = b.replace(b'minSdk = 23', b'minSdk = 23')          # оставляем поддержку Android 6.0
b = b.replace(b'targetSdk = 30', b'targetSdk = 34')
b = b.replace(b'versionCode = 71', b'versionCode = 72')
b = b.replace(b'versionName = "2.6.34"', b'versionName = "2.6.35"')

if b == before:
    print('NOTHING CHANGED')
    sys.exit(1)
with open(p, 'wb') as f:
    f.write(b)

for line in b.decode('cp1251', errors='replace').splitlines():
    if 'minSdk' in line or 'targetSdk' in line or 'versionCode' in line or 'versionName' in line:
        print(line.strip())
