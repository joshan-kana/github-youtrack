const entities = require("@jetbrains/youtrack-scripting-api/entities");
const http = require("@jetbrains/youtrack-scripting-api/http");

const github = (token) => {
  const connection = new http.Connection("https://api.github.com");
  connection.bearerAuth(token);
  connection.addHeader("Accept", "application/vnd.github+json");
  connection.addHeader("Content-Type", "application/json");
  return connection;
};

exports.rule = entities.Issue.onChange({
  title: "Synchronize technical review titles",
  guard: (ctx) =>
    /^[a-z][a-z0-9_-]*-[1-9]\d*$/i.test(ctx.issue.id || "") && ctx.issue.isChanged("summary"),
  action: (ctx) => {
    const issue = ctx.issue;
    const repository = ctx.settings.githubRepository;
    const youtrackUrl = (ctx.settings.youtrackUrl || "").trim().replace(/\/+$/, "");
    if (!/^[a-zA-Z0-9_.-]+\/[a-zA-Z0-9_.-]+$/.test(repository || "") ||
        !/^https?:\/\/[^/?#@\s]+(?:\/[^?#\s]*)?$/.test(youtrackUrl) || !ctx.settings.githubToken) {
      console.warn("GitHub project settings are incomplete");
      return;
    }
    const issueId = issue.id;
    console.log("Synchronizing linked review titles for " + issueId);
    ctx.store("issueId", issueId);
    ctx.store("repository", repository);
    ctx.store("youtrackUrl", youtrackUrl);
    ctx.store("previousSummary", issue.oldValue("summary") || "");
    ctx.store("updatedSummary", issue.summary);
    github(ctx.settings.githubToken).getAsync(
      "/search/issues",
      [
        {
          name: "q",
          value: "repo:" + repository + " is:pr is:open " + issueId,
        },
        { name: "per_page", value: "100" },
      ],
      "syncTitles",
    );
  },
  asyncFunctions: {
    syncTitles: (ctx) => {
      const issue = ctx.issue;
      const issueId = ctx.load("issueId");
      const updatedSummary = ctx.load("updatedSummary");
      const repository = ctx.load("repository");
      const youtrackUrl = ctx.load("youtrackUrl");
      if (issue.summary !== updatedSummary) {
        return;
      }

      const response = ctx.response;
      if (!response || !response.isSuccess) {
        console.warn(
          "Unable to find code reviews linked to " +
            issueId +
            " (HTTP " +
            (response ? response.code : "unavailable") +
            ")",
        );
        return;
      }

      const prefix = issueId + ": ";
      const previousSummary = (ctx.load("previousSummary") || "")
        .replace(/\s+/g, " ")
        .trim();
      const previousTitle = prefix + previousSummary;
      const summary = updatedSummary.replace(/\s+/g, " ").trim();
      const taskUrl = youtrackUrl + "/issue/" + issueId;
      const connection = github(ctx.settings.githubToken);

      const reviews = response.json().items || [];
      console.log(
        "Found " + reviews.length + " review candidates for " + issueId,
      );
      reviews.forEach((review) => {
        if (
          !review.pull_request ||
          (review.body || "").trim() !== taskUrl ||
          !review.title.startsWith(prefix)
        ) {
          return;
        }
        const suffix =
          previousSummary && review.title.startsWith(previousTitle)
            ? review.title.slice(previousTitle.length)
            : "";
        const title = (prefix + summary + suffix).slice(0, 256);
        if (review.title === title) {
          return;
        }
        const updated = connection.patchSync(
          "/repos/" + repository + "/pulls/" + review.number,
          [],
          JSON.stringify({ title: title }),
        );
        if (!updated || updated.code !== 200) {
          console.warn(
            "Unable to update PR #" +
              review.number +
              " (HTTP " +
              (updated ? updated.code : "unavailable") +
              ")",
          );
        }
      });
    },
  },
});
