// swift-tools-version: 6.0

import PackageDescription

let package = Package(
    name: "GeminiLocalAPI",
    platforms: [.macOS(.v12), .iOS(.v15)],
    products: [
        .library(name: "GeminiLocalAPI", targets: ["GeminiLocalAPI"]),
    ],
    targets: [
        .target(name: "GeminiLocalAPI"),
        .testTarget(name: "GeminiLocalAPITests", dependencies: ["GeminiLocalAPI"]),
    ]
)
