# Talky for Android: the release build is not minified (isMinifyEnabled = false), so nothing to keep yet.
# The JNI bridge is called by its JNI names from libtalky_jni.so; keep them if minifying is ever turned on:
-keep class ir.kanar.talky.TalkyNative { *; }
