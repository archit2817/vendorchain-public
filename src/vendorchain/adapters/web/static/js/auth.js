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
    throw new Error(typeof detail === "string" ? detail : "Something went wrong");
  }
  return data;
}

formReg.onsubmit = async (e) => {
  e.preventDefault();
  const fd = new FormData(formReg);
  try {
    const out = await post("/api/auth/register", {
      email: fd.get("email"),
      password: fd.get("password"),
      business_name: fd.get("business_name"),
      industry: fd.get("industry"),
      data_criticality: Number(fd.get("data_criticality")),
    });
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
