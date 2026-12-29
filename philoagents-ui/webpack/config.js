const { CleanWebpackPlugin } = require("clean-webpack-plugin");
const HtmlWebpackPlugin = require("html-webpack-plugin");
const path = require("path");
const webpack = require("webpack");

module.exports = {
    mode: "development",
    devtool: "eval-source-map",
    // 三入口：main = Phaser 2D 版，three3d = 3D 柱廊，login = 账号页
    entry: {
        main: "./src/main.js",
        three3d: "./src/three3d/main3d.js",
        login: "./src/login.js"
    },
    output: {
        path: path.resolve(process.cwd(), 'dist'),
        filename: "[name].bundle.js"
    },
    module: {
        rules: [
            {
                test: /\.js$/,
                exclude: /node_modules/,
                use: {
                    loader: "babel-loader"
                }
            },
            {
                test: [/\.vert$/, /\.frag$/],
                use: "raw-loader"
            },
            {
                test: /\.(gif|png|jpe?g|svg|xml|glsl)$/i,
                use: "file-loader"
            }
        ]
    },
    devServer: {
        host: "0.0.0.0",
        // compose publishes this container on another host port, so let the HMR client
        // derive its socket URL from the page it was served from instead of baking in 8080.
        client: {webSocketURL: "auto://0.0.0.0:0/ws"}
    },
    plugins: [
        new CleanWebpackPlugin({
            cleanOnceBeforeBuildPatterns: [path.join(__dirname, "dist/**/*")]
        }),
        new webpack.DefinePlugin({
            __TRIAL_STATS__: JSON.stringify(process.env.PHILOAGENTS_ANALYTICS === '1'),
            "typeof CANVAS_RENDERER": JSON.stringify(true),
            "typeof WEBGL_RENDERER": JSON.stringify(true),
            "typeof WEBGL_DEBUG": JSON.stringify(true),
            "typeof EXPERIMENTAL": JSON.stringify(true),
            "typeof PLUGIN_3D": JSON.stringify(false),
            "typeof PLUGIN_CAMERA3D": JSON.stringify(false),
            "typeof PLUGIN_FBINSTANT": JSON.stringify(false),
            "typeof FEATURE_SOUND": JSON.stringify(true)
        }),
        new HtmlWebpackPlugin({
            template: "./index.html",
            filename: "index.html",
            chunks: ["main"]
        }),
        new HtmlWebpackPlugin({
            template: "./index3d.html",
            filename: "3d.html",
            chunks: ["three3d"]
        }),
        new HtmlWebpackPlugin({
            template: "./login.html",
            filename: "login.html",
            chunks: ["login"]
        })
    ]
};
