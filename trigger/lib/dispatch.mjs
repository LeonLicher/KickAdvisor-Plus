export function dispatchReport(repo, token, dispatch) {
  const url = "https://api.github.com/repos/" + repo + "/actions/workflows/actions.yml/dispatches";
  return dispatch(url, {
    method: "POST",
    redirect: "error",
    headers: {
      Authorization: "Bearer " + token,
      Accept: "application/vnd.github+json",
      "User-Agent": "KickAdvisor-Plus",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ ref: "main", inputs: { budgets_only: false } }),
    signal: AbortSignal.timeout(10000),
  });
}
