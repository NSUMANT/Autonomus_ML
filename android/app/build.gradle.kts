import java.net.URI

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

fun validatedApiBaseUrl(raw: String, requireHttps: Boolean): String {
    val value = raw.trim()
    val uri = try { URI(value) } catch (error: Exception) {
        throw GradleException("API_BASE_URL is not a valid URL: ${error.message}")
    }
    val scheme = uri.scheme?.lowercase()
    require(scheme == "http" || scheme == "https") { "API_BASE_URL must use http or https." }
    require(!requireHttps || scheme == "https") { "Release builds require an HTTPS API_BASE_URL." }
    require(uri.isAbsolute && !uri.host.isNullOrBlank()) { "API_BASE_URL must include a valid hostname." }
    require(uri.rawUserInfo == null && uri.rawQuery == null && uri.rawFragment == null) {
        "API_BASE_URL cannot contain credentials, a query, or a fragment."
    }
    val normalized = if (uri.rawPath.orEmpty().endsWith('/')) value else "$value/"
    return normalized.replace("\\", "\\\\").replace("\"", "\\\"")
}

val releaseBuildRequested = gradle.startParameter.taskNames.any { it.contains("release", ignoreCase = true) }

android {
    namespace = "com.autonomousml.engine"
    compileSdk = 37

    defaultConfig {
        applicationId = "com.autonomousml.engine"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    buildTypes {
        debug {
            // One debug APK works on both emulators and physical devices through
            // a per-device ADB reverse mapping. No Gradle property can override it.
            buildConfigField("String", "API_BASE_URL", "\"http://127.0.0.1:8000/\"")
        }
        release {
            val apiBaseUrl = providers.gradleProperty("API_BASE_URL").orNull
            if (releaseBuildRequested && apiBaseUrl == null) {
                throw GradleException("Set -PAPI_BASE_URL=https://<deployed-backend>/ before building a release.")
            }
            buildConfigField(
                "String",
                "API_BASE_URL",
                "\"${validatedApiBaseUrl(apiBaseUrl ?: "https://api.example.invalid/", requireHttps = releaseBuildRequested)}\"",
            )
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlin {
        compilerOptions {
            jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
        }
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2025.08.00")
    implementation(composeBom)
    androidTestImplementation(composeBom)

    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.core:core-ktx:1.16.0")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.9.2")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.9.2")
    implementation("androidx.lifecycle:lifecycle-viewmodel-ktx:2.9.2")
    implementation("com.squareup.retrofit2:retrofit:2.11.0")
    implementation("com.squareup.retrofit2:converter-gson:2.11.0")

    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    androidTestImplementation("androidx.test:runner:1.6.2")
    debugImplementation("androidx.compose.ui:ui-test-manifest")

    debugImplementation("androidx.compose.ui:ui-tooling")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.10.2")
}

tasks.register<Exec>("setupAndroidDebug") {
    group = "development"
    description = "Start/check local backend services and configure ADB reverse forwarding for Android Studio."
    val setupScript = rootProject.projectDir.parentFile.resolve("scripts/setup_android_debug.sh")
    commandLine("bash", setupScript.absolutePath, "--start-backend")
}
