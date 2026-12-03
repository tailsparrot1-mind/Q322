const statusNode = document.getElementById("status");

function show(message) {
  if (statusNode) statusNode.textContent = message;
}

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function checkOrder() {
  let order;
  try {
    order = JSON.parse(sessionStorage.getItem("vkus_order_status") || "null");
  } catch {
    order = null;
  }

  if (!order || typeof order.order_id !== "string" || typeof order.status_token !== "string") {
    show("Возврат получен. Если оплата прошла, дождитесь письма с лицензионным ключом.");
    return;
  }

  const orderId = order.order_id;
  const token = order.status_token;
  show("Ожидаем серверное подтверждение платежа…");
  let paymentConfirmed = false;

  for (let attempt = 0; attempt < 30; attempt += 1) {
    try {
      const response = await fetch("/api/orders/" + encodeURIComponent(orderId), {
        headers: { Authorization: "Bearer " + token, Accept: "application/json" },
        cache: "no-store",
      });
      if (response.status === 404) {
        show("Не удалось проверить заказ. Если оплата прошла, ключ будет отправлен на email.");
        sessionStorage.removeItem("vkus_order_status");
        return;
      }
      if (!response.ok) throw new Error("status_check_failed");
      const data = await response.json();

      if (data.status === "paid") {
        paymentConfirmed = true;
        if (data.license_delivery_status === "sent") {
          show("Оплата подтверждена. Лицензионный ключ отправлен на указанный email.");
        } else if (data.license_delivery_status === "failed") {
          show("Оплата подтверждена, но письмо с ключом не доставлено. Нужна повторная отправка.");
        } else {
          show("Оплата подтверждена. Готовим письмо с лицензионным ключом…");
        }
        sessionStorage.removeItem("vkus_order_status");
        return;
      }
      if (data.status !== "pending") {
        show("Текущий статус заказа: " + data.status + ". При необходимости обратитесь в поддержку.");
        sessionStorage.removeItem("vkus_order_status");
        return;
      }
    } catch {
      // A temporary network error is retried during the short polling window.
    }
    await wait(2000);
  }

  show(paymentConfirmed
    ? "Оплата подтверждена, но письмо с ключом ещё не отправлено. Проверьте почту позже; повторно оплачивать заказ не нужно."
    : "Платёж пока не подтверждён. Не оплачивайте заказ повторно: обновите страницу чуть позже или проверьте почту.");
  sessionStorage.removeItem("vkus_order_status");
}

checkOrder();
