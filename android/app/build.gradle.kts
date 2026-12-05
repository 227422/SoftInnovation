plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
}

android {
    namespace = "campus.app"
    compileSdk {
        version = release(37)
    }

    defaultConfig {
        applicationId = "campus.app"
        minSdk = 26
        targetSdk = 37
        versionCode = 4
        versionName = "0.3.0-dev.2"

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    /**
     * 固定 debug 签名：dev/demo 包共用工程内这把钥匙。
     * 安卓的默认 debug keystore 按用户账户各存一份（%USERPROFILE%\.android\debug.keystore），
     * 换个账户或换台机器构建，签名就变了，旧包会因"签名冲突"无法覆盖安装。
     * 这里的密码是 Android 调试密钥的公开固定值，仅用于 debug 包，不是生产凭据。
     */
    signingConfigs {
        getByName("debug") {
            val fixedKey = file("debug.keystore")
            if (fixedKey.exists()) {
                storeFile = fixedKey
                storePassword = "android"
                keyAlias = "androiddebugkey"
                keyPassword = "android"
            }
            // 没有这个文件时保持 Gradle 默认行为（用 ~/.android/debug.keystore），
            // 保证任何环境都能构建，只是签名会随账户变化。
        }
    }

    buildTypes {
        debug {
            signingConfig = signingConfigs.getByName("debug")
        }
        release {
            optimization {
                enable = true
                packageScope = setOf("androidx.**", "kotlin.**", "kotlinx.**")
            }
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }

    /**
     * dev：连本机后端，日常开发用。
     * demo：完全离线的演示包，内置真实抓取快照，发给别人也能直接看。
     */
    flavorDimensions += "mode"
    productFlavors {
        create("dev") {
            dimension = "mode"
            buildConfigField("boolean", "OFFLINE_DEMO", "false")
        }
        create("demo") {
            dimension = "mode"
            buildConfigField("boolean", "OFFLINE_DEMO", "true")
            applicationIdSuffix = ".demo"
            versionNameSuffix = "-demo"
        }
    }
    testOptions {
        unitTests.all {
            // 本地真实后端集成测试用：默认跳过，只有显式传入 URL 时才执行。
            it.systemProperty(
                "campus.backend.url",
                System.getProperty("campus.backend.url") ?: "",
            )
        }
    }
}

dependencies {
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.okhttp)
    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.kotlinx.serialization.json)
    testImplementation(libs.junit)
    testImplementation(libs.okhttp.mockwebserver)
    testImplementation(libs.kotlinx.coroutines.test)
    androidTestImplementation(platform(libs.androidx.compose.bom))
    androidTestImplementation(libs.androidx.compose.ui.test.junit4)
    androidTestImplementation(libs.androidx.espresso.core)
    androidTestImplementation(libs.androidx.junit)
    debugImplementation(libs.androidx.compose.ui.test.manifest)
    debugImplementation(libs.androidx.compose.ui.tooling)
}