const entities = require("@jetbrains/youtrack-scripting-api/entities");
const workflow = require("@jetbrains/youtrack-scripting-api/workflow");

exports.rule = entities.Issue.onChange({
  title: "Preserve protected states during GitHub synchronization",
  guard: (ctx) =>
    ctx.settings.syncUser &&
    ctx.currentUser.id === ctx.settings.syncUser.id &&
    ctx.issue.fields.isChanged(ctx.settings.stateField),
  action: (ctx) => {
    const protectedStates = ctx.settings.protectedStates
      .split(",")
      .map((name) => name.trim())
      .filter(Boolean);
    workflow.check(protectedStates.length > 0, "Configure at least one protected state for GitHub synchronization");

    const previous = ctx.issue.fields.oldValue(ctx.settings.stateField);
    workflow.check(
      !previous || !protectedStates.includes(previous.name),
      "GitHub synchronization cannot change an issue out of a protected state",
    );
  },
});
