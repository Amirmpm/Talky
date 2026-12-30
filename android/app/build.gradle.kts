plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// ---- the engine: core/talky-jni built by cargo into libtalky_jni.so for each Android target ----
// Which Rust targets to build (the ABIs the APK then holds); override with -Ptalky.rust.targets=aarch64-linux-android
val rustTargets: List<String> = (providers.gradleProperty("talky.rust.targets").orNull
    ?: "aarch64-linux-android,x86_64-linux-android").split(',').map(String::trim).filter(String::isNotEmpty)
val minApi = 24
val isWindows = System.getProperty("os.name").lowercase().contains("windows")

fun abiOf(target: String): String = when (target) {
    "aarch64-linux-android" -> "arm64-v8a"
    "armv7-linux-androideabi" -> "armeabi-v7a"
    "x86_64-linux-android" -> "x86_64"
    "i686-linux-android" -> "x86"
    else -> throw GradleException("unknown Rust target $target")
}

/** The NDK's prebuilt toolchain for this host: cargo links with its `*<api>-clang` wrapper. */
fun ndkPrebuiltDir(): File {
    val home = System.getenv("ANDROID_NDK_HOME") ?: System.getenv("ANDROID_NDK_ROOT")
        ?: throw GradleException("ANDROID_NDK_HOME is not set: the Rust library is linked with the NDK's clang (android/README.md, Build)")
    val prebuilt = File(home, "toolchains/llvm/prebuilt")
    val os = System.getProperty("os.name").lowercase()
    val arm = System.getProperty("os.arch").lowercase().let { it.contains("aarch64") || it.contains("arm") }
    val wanted = when {
        isWindows -> "windows-x86_64"
        os.contains("mac") || os.contains("darwin") -> if (arm) "darwin-arm64" else "darwin-x86_64"
        else -> "linux-x86_64"
    }
    for (tag in listOf(wanted, "darwin-x86_64", "darwin-arm64", "linux-x86_64", "windows-x86_64")) {
        val dir = File(prebuilt, tag)
        if (File(dir, "bin").isDirectory) return dir
    }
    throw GradleException("no prebuilt NDK toolchain found under $prebuilt ($home is not an NDK?)")
}

val coreDir: File = rootProject.file("../core")
// Where cargo builds: the app's build directory, or TALKY_RUST_TARGET_DIR when set (CI caches that directory)
val rustTargetDir: Provider<Directory> = System.getenv("TALKY_RUST_TARGET_DIR")
    ?.let { path -> providers.provider { rootProject.layout.projectDirectory.dir(path) } }
    ?: layout.buildDirectory.dir("rustTarget")
val jniLibsDir = layout.buildDirectory.dir("talkyJniLibs")
val cargo = providers.gradleProperty("talky.rust.cargo").orNull ?: "cargo"

val cargoBuilds: Map<String, TaskProvider<Exec>> = rustTargets.associateWith { target ->
    val triple = if (target == "armv7-linux-androideabi") "armv7a-linux-androideabi" else target
    val linker = File(ndkPrebuiltDir(), "bin/$triple$minApi-clang${if (isWindows) ".cmd" else ""}")  // NDK wrappers: <triple><api>-clang
    tasks.register<Exec>("cargoBuild${target.replace('-', '_')}") {
        group = "rust"
        description = "Builds libtalky_jni.so for $target with the NDK toolchain"
        workingDir = coreDir
        inputs.files(fileTree(coreDir) { exclude("**/target/**") })
        outputs.file(rustTargetDir.map { it.file("$target/release/libtalky_jni.so") })
        doFirst {
            if (!linker.isFile) throw GradleException("the NDK linker $linker does not exist (set ANDROID_NDK_HOME to an NDK r19 or newer)")
        }
        environment("CARGO_TARGET_DIR", rustTargetDir.get().asFile.absolutePath)
        environment("CARGO_TARGET_${target.uppercase().replace('-', '_')}_LINKER", linker.absolutePath)
        commandLine(cargo, "build", "--release", "--locked", "--target", target, "--manifest-path", "talky-jni/Cargo.toml")
    }
}

val copyRustLibs = tasks.register<Copy>("copyRustLibs") {
    group = "rust"
    description = "Copies the built libraries into the app's jniLibs directory"
    dependsOn(cargoBuilds.values)
    into(jniLibsDir.get().asFile)
    for (target in rustTargets) {
        from(rustTargetDir.map { it.file("$target/release/libtalky_jni.so") }) { into(abiOf(target)) }
    }
}

android {
    namespace = "ir.kanar.talky"
    compileSdk = 34

    defaultConfig {
        applicationId = "ir.kanar.talky"
        minSdk = minApi
        targetSdk = 34
        versionCode = 1
        versionName = "3.0.0"
        ndk {
            abiFilters += rustTargets.map(::abiOf)
        }
    }

    buildTypes {
        release {
            // no signing config here: assembleRelease makes an unsigned APK (app-release-unsigned.apk)
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    sourceSets {
        getByName("main") {
            jniLibs.srcDir(jniLibsDir.get().asFile)
        }
    }
}

tasks.named("preBuild") {
    dependsOn(copyRustLibs)
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
}
