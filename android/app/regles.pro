# Le pont entre la page et l'appli : ses méthodes sont appelées par leur nom depuis JavaScript
-keepattributes JavascriptInterface
-keepclassmembers class studio.tchangy.sonowalk.Pont { @android.webkit.JavascriptInterface <methods>; }
# Guava : annotations utilisées seulement à la compilation
-dontwarn com.google.errorprone.annotations.**
-dontwarn com.google.j2objc.annotations.**
-dontwarn javax.annotation.**
-dontwarn org.checkerframework.**
-dontwarn afu.org.checkerframework.**
