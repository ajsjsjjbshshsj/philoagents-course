const game = db.getSiblingDB("philoagents");
game.createUser({
    user: "game",
    pwd: process.env.APP_DB_PASSWORD,
    roles: [{ role: "readWrite", db: "philoagents" }],
});
