const plansNode = document.getElementById("plans");
const notice = document.getElementById("notice");
const pay = document.getElementById("pay");
const planOrder = ["Базовый", "Стандартный", "Премиум"];
let selectedPlan = null;

const money = (minor, currency) =>
  new Intl.NumberFormat("ru-RU", {
    style: "currency",
    currency: currency || "RUB",
    maximumFractionDigits: 0,
  }).format(minor / 100);

function selectPlan(plan, button) {
  selectedPlan = plan;
  document.querySelectorAll(".plan .choose").forEach((item) => {
    item.textContent = "Выбрать тариф";
    item.setAttribute("aria-pressed", "false");
  });
  button.textContent = "Выбран";
  button.setAttribute("aria-pressed", "true");
  pay.disabled = false;
  notice.textContent = "Выбран тариф: " + plan.title + ". Укажите email для получения ключа.";
}

async function loadPlans() {
  try {
    const response = await fetch("/api/plans", {
      headers: { accept: "application/json" },
    });
    if (!response.ok) throw new Error("HTTP " + response.status);

    const data = await response.json();
    plansNode.replaceChildren();

    if (!Array.isArray(data.plans) || !data.plans.length) {
      const empty = document.createElement("div");
      empty.className = "empty";
      empty.textContent = "Каталог лицензий временно недоступен.";
      plansNode.append(empty);
      return;
    }

    const plans = [...data.plans].sort((a, b) => {
      const ai = planOrder.indexOf(a.title);
      const bi = planOrder.indexOf(b.title);
      return (ai < 0 ? 99 : ai) - (bi < 0 ? 99 : bi);
    });

    for (const plan of plans) {
      const card = document.createElement("article");
      card.className = "plan";

      const title = document.createElement("h3");
      title.textContent = plan.title;

      const description = document.createElement("p");
      description.textContent = plan.description || "";

      const price = document.createElement("div");
      price.className = "price";
      price.textContent = money(plan.amount_minor, plan.currency);

      const button = document.createElement("button");
      button.type = "button";
      button.className = "choose";
      button.textContent = "Выбрать тариф";
      button.setAttribute("aria-pressed", "false");
      button.addEventListener("click", () => selectPlan(plan, button));

      card.append(title, description, price, button);
      plansNode.append(card);
    }
  } catch {
    plansNode.replaceChildren();
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.textContent = "Не удалось загрузить каталог. Попробуйте обновить страницу.";
    plansNode.append(empty);
  }
}

document.getElementById("checkout").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!selectedPlan) return;

  pay.disabled = true;
  notice.textContent = "Создаём защищённый заказ…";

  try {
    const response = await fetch("/api/orders", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        accept: "application/json",
      },
      body: JSON.stringify({
        plan_id: selectedPlan.id,
        email: document.getElementById("email").value.trim(),
      }),
    });
    const data = await response.json();

    if (!response.ok) throw new Error(data.error || "Не удалось создать заказ");
    if (typeof data.status_token !== "string" || typeof data.order_id !== "string") {
      throw new Error("Сервер не вернул данные для проверки заказа");
    }

    sessionStorage.setItem(
      "vkus_order_status",
      JSON.stringify({
        order_id: data.order_id,
        status_token: data.status_token,
      }),
    );
    notice.textContent = "Заказ создан. Открываем защищённую страницу оплаты…";
    window.location.assign(data.payment_url);
  } catch (error) {
    notice.textContent = "Ошибка: " + (error.message || "попробуйте позже");
    pay.disabled = false;
  }
});

loadPlans();
