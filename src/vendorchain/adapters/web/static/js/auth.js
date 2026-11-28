const err = document.getElementById("err");
const formReg = document.getElementById("form-reg");
const formIn = document.getElementById("form-in");
const tabReg = document.getElementById("tab-reg");
const tabIn = document.getElementById("tab-in");

function show(mode) {
  const reg = mode === "reg";
  formReg.classList.toggle("hidden", !reg);
  formIn.classList.toggle("hidden", reg);
  tabReg.classList.toggle("on", reg);
  tabIn.classList.toggle("on", !reg);
  err.textContent = "";
}

tabReg.onclick = () => show("reg");
tabIn.onclick = () => show("in");
if (location.hash === "#signin") show("in");

async function post(url, body) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = data.detail;
    const msg = typeof detail === "string" ? detail : "Something went wrong";
    throw new Error(msg.charAt(0).toUpperCase() + msg.slice(1));
  }
  return data;
}

const skipBiz = document.getElementById("skip-biz");
const bizFields = document.getElementById("biz-fields");
skipBiz.onchange = () => {
  bizFields.classList.toggle("hidden", skipBiz.checked);
  formReg.elements.business_name.required = !skipBiz.checked;
};

formReg.onsubmit = async (e) => {
  e.preventDefault();
  const fd = new FormData(formReg);
  const body = { email: fd.get("email"), password: fd.get("password") };
  if (!skipBiz.checked) {
    body.business_name = fd.get("business_name");
    body.industry = fd.get("industry");
    body.data_criticality = Number(fd.get("data_criticality"));
  }
  try {
    const out = await post("/api/auth/register", body);
    // Drop any business remembered from an earlier account in this browser.
    localStorage.removeItem("vc_org");
    localStorage.removeItem("vc_real_org");
    if (out.org_id) localStorage.setItem("vc_org", out.org_id);
    location.href = "/app";
  } catch (ex) {
    err.textContent = ex.message;
  }
};

formIn.onsubmit = async (e) => {
  e.preventDefault();
  const fd = new FormData(formIn);
  try {
    await post("/api/auth/login", {
      email: fd.get("email"),
      password: fd.get("password"),
    });
    location.href = "/app";
  } catch (ex) {
    err.textContent = ex.message;
  }
};
