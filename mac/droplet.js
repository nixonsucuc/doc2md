const app = Application.currentApplication()
app.includeStandardAdditions = true

const quoted = text => `'${text.replace(/'/g, `'\\''`)}'`
const count = (number, noun) => `${number} ${noun}${number === 1 ? "" : "s"}`
const nameOf = path => path.split("/").pop()

const REASONS = {
  no_key: "need a Gemini API key",
  cap: "are over the per-document cap",
  budget: "are over today's budget",
  failed: "could not be described",
}

function run() {
  const settings = `${app.pathTo("home folder")}/Applications/doc2md Settings.app`
  app.doShellScript(`open ${quoted(settings)}`)
}

function openDocuments(documents) {
  const paths = documents.map(String)
  const results = convertAll(paths, "Converting to Markdown…")

  const held = results.filter(result => result.undescribed_reason === "approval")
  if (held.length && approves(held)) {
    const described = convertAll(held.map(result => result.source), "Describing diagrams…", "--vision-ok")
    for (const result of described) results[results.findIndex(({ source }) => source === result.source)] = result
  }
  Progress.description = "Done"
  Progress.additionalDescription = ""
  report(results)
}

function convertAll(paths, description, option = "") {
  Progress.description = description
  Progress.totalUnitCount = paths.length
  return paths.map((path, index) => {
    Progress.additionalDescription = nameOf(path)
    const result = convert(path, option)
    Progress.completedUnitCount = index + 1
    return result
  })
}

function convert(path, option) {
  const script = quoted(app.pathToResource("convert.sh").toString())
  try {
    return JSON.parse(app.doShellScript(`${script} ${option} ${quoted(path)} || true`))
  } catch (error) {
    return { source: path, error: `doc2md did not run. Reinstall it, then run mac/build.sh.\n\n${error.message}` }
  }
}

function approves(held) {
  const total = key => held.reduce((sum, result) => sum + result[key], 0)
  const tokens = total("undescribed_tokens")
  const share = Math.round((100 * tokens) / held[0].daily_budget)
  const message =
    `Converted, but ${count(total("diagrams_undescribed"), "diagram")} not described yet.\n\n` +
    `Describing them costs about ${tokens.toLocaleString("en-US")} tokens (${share}% of your daily budget).`
  const buttons = ["Leave them", "Describe them"]
  const answer = app.displayDialog(message, {
    withTitle: "doc2md", withIcon: "caution", buttons, defaultButton: "Describe them",
  })
  return answer.buttonReturned === "Describe them"
}

function report(results) {
  const failed = results.filter(result => result.error)
  const converted = results.filter(result => !result.error)

  if (converted.length) {
    app.displayNotification(`${count(converted.length, "file")} converted`, {
      withTitle: "doc2md", subtitle: outcome(converted),
    })
  }
  if (failed.length) {
    const details = failed.map(result => `${nameOf(result.source)}: ${result.error}`).join("\n\n")
    app.displayDialog(details, { withTitle: "Could not convert", withIcon: "stop", buttons: ["OK"], defaultButton: "OK" })
  }
}

function outcome(converted) {
  const undescribed = converted.find(result => REASONS[result.undescribed_reason])
  if (undescribed) {
    return `${count(undescribed.diagrams_undescribed, "diagram")} ${REASONS[undescribed.undescribed_reason]}`
  }
  const tokens = converted.reduce((sum, result) => sum + result.tokens, 0)
  if (tokens) return `${tokens.toLocaleString("en-US")} vision tokens used`
  return `Saved as ${nameOf(converted[converted.length - 1].markdown)}`
}
