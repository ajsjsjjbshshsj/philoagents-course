const { CleanWebpackPlugin } = require("clean-webpack-plugin");
const CopyPlugin = require('copy-webpack-plugin');
const HtmlWebpackPlugin = require("html-webpack-plugin");
const path = require("path");
const TerserPlugin = require("terser-webpack-plugin");
const webpack = require("webpack");

// Only this public origin is exposed to the browser, never server credentials.
const apiOrigin = process.env.PHILOAGENTS_API_URL || "";
if (apiOrigin && (!apiOrigin.startsWith("https://") || new URL(apiOrigin).origin !== apiOrigin)) {
    throw new Error("PHILOAGENTS_API_URL must be an HTTPS origin without a trailing slash");
}

const line = "---------------------------------------------------------";
const msg = `❤️❤️❤️ Tell us about your game! - games@phaser.io ❤️❤️❤️`;
process.stdout.write(`${line}\n${msg}\n${line}\n`);

module.exports = {
    mode: "production",
    // 三入口：main = Phaser 2D 版，three3d = 3D 柱廊，login = 账号页
    entry: {
        main: "./src/main.js",
        three3d: "./src/three3d/main3d.js",
        login: "./src/login.js"
    },
    output: {
        path: path.resolve(process.cwd(), 'dist'),
        filename: "./[name].bundle.min.js"
    },
    devtool: false,
    performance: {
        maxEntrypointSize: 2500000,
        maxAssetSize: 1200000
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
    optimization: {
        minimizer: [
            new TerserPlugin({
                terserOptions: {
                    output: {
                        comments: false
                    }
                }
            })
        ]
    },
    plugins: [
        new CleanWebpackPlugin(),
        new webpack.DefinePlugin({
            __TRIAL_STATS__: JSON.stringify(process.env.PHILOAGENTS_ANALYTICS === '1'),
            __PHILOAGENTS_API_ORIGIN__: JSON.stringify(apiOrigin),
            "typeof CANVAS_RENDERER": JSON.stringify(true),
            "typeof WEBGL_RENDERER": JSON.stringify(true),
            "typeof WEBGL_DEBUG": JSON.stringify(false),
            "typeof EXPERIMENTAL": JSON.stringify(false),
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
        }),
        new CopyPlugin({
            patterns: [
                { from: 'public/assets', to: 'assets' },
                { from: 'public/favicon.png', to: 'favicon.png' },
                { from: 'public/roundtable.css', to: 'roundtable.css' },
                { from: 'public/style.css', to: 'style.css' }
            ],
        }),
    ]
};
