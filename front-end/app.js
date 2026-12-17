const userSelect = document.getElementById("userSelect");
const userMeta = document.getElementById("userMeta");
const vizToggle = document.getElementById("vizToggle");
const threadLabel = document.getElementById("threadLabel");
const newThreadBtn = document.getElementById("newThreadBtn");
const traceList = document.getElementById("traceList");
const statusBadge = document.getElementById("statusBadge");
const chatFeed = document.getElementById("chatFeed");
const hitlCard = document.getElementById("hitlCard");
const hitlTables = document.getElementById("hitlTables");
const hitlSqlInput = document.getElementById("hitlSqlInput");
const approverSelect = document.getElementById("approverSelect");
const approveBtn = document.getElementById("approveBtn");
const rejectBtn = document.getElementById("rejectBtn");
const chatForm = document.getElementById("chatForm");
const questionInput = document.getElementById("questionInput");
const sendBtn = document.getElementById("sendBtn");

let users = [];
let threadId = `ui-${Date.now()}`;
threadLabel.textContent = threadId;

function setStatus(text, cls) {
  statusBadge.textContent = text;
  statusBadge.className = `badge ${cls}`;
}

function addTrace(text) {
  if (traceList.children.length === 1 && traceList.firstElementChild.classList.contains("muted")) {
    traceList.innerHTML = "";
  }
  const li = document.createElement("li");
  li.className = "trace-item";
  li.textContent = text;
  traceList.appendChild(li);
  traceList.scrollTop = traceList.scrollHeight;
}

function appendMessage(text, type = "assistant") {
  const div = document.createElement("div");
  div.className = `msg msg-${type}`;
  div.textContent = text;
  chatFeed.appendChild(div);
  chatFeed.scrollTop = chatFeed.scrollHeight;
  return div;
}

function renderArtifactInto(container, chartPath) {
  if (!chartPath) return;
  const marker = "/artifacts/";
  const idx = chartPath.indexOf(marker);
  const rel = idx !== -1 ? chartPath.slice(idx + marker.length) : chartPath.split("/").slice(-2).join("/");
  const img = document.createElement("img");
  img.src = `/api/v1/artifacts/${rel}`;
  img.alt = "Generated Chart";
  img.className = "chart-img";
  container.appendChild(img);
}

function updateUserMeta() {
  const selected = users.find((u) => u.user_id === userSelect.value);
  if (!selected) return;
  userMeta.innerHTML = `
    <div><strong>Tenant:</strong> ${selected.tenant_id}</div>
    <div><strong>Roles:</strong> ${selected.roles.join(", ")}</div>
    <div><strong>HITL Approver:</strong> ${selected.can_approve_hitl ? "Yes" : "No"}</div>
  `;
}

async function loadUsers() {
  const res = await fetch("/api/v1/users");
  const data = await res.json();
  users = data.users || [];

  userSelect.innerHTML = "";
  approverSelect.innerHTML = "";

  for (const u of users) {
    const opt = document.createElement("option");
    opt.value = u.user_id;
    opt.textContent = `${u.full_name} (${u.user_id})`;
    userSelect.appendChild(opt);

    const appOpt = document.createElement("option");
    appOpt.value = u.user_id;
    appOpt.textContent = `${u.full_name} — ${u.tenant_id} ${u.can_approve_hitl ? "[DBA]" : "[No HITL]"}`;
    if (u.can_approve_hitl) appOpt.selected = true;
    approverSelect.appendChild(appOpt);
  }
  updateUserMeta();
}

userSelect.addEventListener("change", updateUserMeta);

newThreadBtn.addEventListener("click", () => {
  threadId = `ui-${Date.now()}`;
  threadLabel.textContent = threadId;
  hitlCard.classList.add("hidden");
  traceList.innerHTML = '<li class="muted">Waiting for query...</li>';
  setStatus("Ready", "badge-idle");
});

document.querySelectorAll(".chip").forEach((btn) => {
  btn.addEventListener("click", () => {
    questionInput.value = btn.dataset.prompt;
    questionInput.focus();
  });
});

chatForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const question = questionInput.value.trim();
  if (!question) return;

  const selectedUser = users.find((u) => u.user_id === userSelect.value);
  appendMessage(question, "user");
  questionInput.value = "";
  hitlCard.classList.add("hidden");
  traceList.innerHTML = "";
  setStatus("Streaming...", "badge-running");
  sendBtn.disabled = true;

  const assistantBox = appendMessage("", "assistant");

  try {
    const res = await fetch("/api/v1/query/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        thread_id: threadId,
        user_id: selectedUser?.user_id,
        tenant_id: selectedUser?.tenant_id,
        user_roles: selectedUser?.roles,
        needs_visualization: vizToggle.checked,
      }),
    });

    if (!res.ok) {
      const err = await res.json();
      assistantBox.className = "msg msg-error";
      assistantBox.textContent = err.error || `HTTP ${res.status}`;
      setStatus("Blocked / Error", "badge-err");
      sendBtn.disabled = false;
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop() || "";

      for (const rawEvent of parts) {
        if (!rawEvent.startsWith("data: ")) continue;
        const evt = JSON.parse(rawEvent.slice(6));

        if (evt.type === "node_update") {
          addTrace(`${evt.node} (${(evt.updated_keys || []).join(", ")})`);
        } else if (evt.type === "token") {
          assistantBox.textContent += evt.content;
          chatFeed.scrollTop = chatFeed.scrollHeight;
        } else if (evt.type === "hitl_required") {
          setStatus("Paused for DBA Approval", "badge-warn");
          hitlTables.textContent = `Tables: ${(evt.tables_referenced || []).join(", ")}`;
          hitlSqlInput.value = evt.pending_sql || "";
          hitlCard.classList.remove("hidden");
          if (!assistantBox.textContent.trim()) {
            assistantBox.textContent = "Paused at HITL DBA gate. Review and approve/reject the SQL below.";
          }
        } else if (evt.type === "done") {
          setStatus("Completed", "badge-ok");
          if (evt.final_summary) {
            assistantBox.textContent = evt.final_summary;
          } else if (evt.execution_error) {
            assistantBox.className = "msg msg-error";
            assistantBox.textContent = evt.execution_error;
          }
          renderArtifactInto(assistantBox, evt.chart_artifact_path);
        } else if (evt.type === "error") {
          setStatus("Error", "badge-err");
          assistantBox.className = "msg msg-error";
          assistantBox.textContent = evt.detail || "Unknown streaming error";
        }
      }
    }
  } catch (err) {
    assistantBox.className = "msg msg-error";
    assistantBox.textContent = `Network error: ${err.message}`;
    setStatus("Error", "badge-err");
  } finally {
    sendBtn.disabled = false;
  }
});

async function submitDbaDecision(approved) {
  approveBtn.disabled = true;
  rejectBtn.disabled = true;
  setStatus("Resuming workflow...", "badge-running");

  try {
    const res = await fetch("/api/v1/admin/resume", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        thread_id: threadId,
        approver_id: approverSelect.value,
        approved,
        edited_sql: hitlSqlInput.value,
      }),
    });

    const data = await res.json();
    if (!res.ok) {
      appendMessage(data.error || `HTTP ${res.status}`, "error");
      setStatus("Authorization Error", "badge-err");
      return;
    }

    hitlCard.classList.add("hidden");
    addTrace(`dba_interrupt -> ${data.dba_approval_status}`);

    const box = appendMessage(
      data.final_summary || data.execution_error || `Status: ${data.dba_approval_status}`,
      data.execution_error && !data.final_summary ? "error" : "assistant"
    );

    if (data.sql_query) {
      const pre = document.createElement("pre");
      pre.className = "sql-block";
      pre.textContent = data.sql_query;
      box.appendChild(pre);
    }

    renderArtifactInto(box, data.chart_artifact_path);
    setStatus("Completed", "badge-ok");
  } catch (err) {
    appendMessage(`Resume failed: ${err.message}`, "error");
    setStatus("Error", "badge-err");
  } finally {
    approveBtn.disabled = false;
    rejectBtn.disabled = false;
  }
}

approveBtn.addEventListener("click", () => submitDbaDecision(true));
rejectBtn.addEventListener("click", () => submitDbaDecision(false));

loadUsers();
