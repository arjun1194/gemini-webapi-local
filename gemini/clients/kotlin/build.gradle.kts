plugins {
    kotlin("jvm") version "2.4.10"
}

group = "io.github.google-unofficial-apis"
version = "0.1.0"

repositories {
    mavenCentral()
}

kotlin {
    jvmToolchain(17)
    explicitApi()
}

val contractTest by tasks.registering(JavaExec::class) {
    dependsOn(tasks.testClasses)
    classpath = sourceSets["test"].runtimeClasspath
    mainClass.set("io.github.googleunofficial.gemini.kotlin.ClientContractTestKt")
}

tasks.check {
    dependsOn(contractTest)
}
