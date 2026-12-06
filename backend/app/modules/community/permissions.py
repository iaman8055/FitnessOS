from app.security.permissions import define

COMMUNITY_READ = define(
    "community.read", "community", "View the community feed, notices, events and competitions"
)
COMMUNITY_POST = define(
    "community.post", "community", "Post to the community feed and comment as staff"
)
COMMUNITY_MANAGE = define(
    "community.manage",
    "community",
    "Manage notices, events, competitions and achievements, and moderate the feed",
)
