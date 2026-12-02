/**
 * 发信：只走 HTTP API，Workers 不支持 SMTP。
 *
 * 环境变量：
 *   EMAIL_API_KEY  发信服务的 API Key
 *   EMAIL_FROM     发件人地址（必须是服务里验证过的域名）
 *   EMAIL_PROVIDER resend（默认）| brevo
 */

export function mailConfigured(env) {
  return Boolean(env.EMAIL_API_KEY && env.EMAIL_FROM);
}

/** 通用纯文本发信；登录验证码、申请回执与审核结果共用。 */
export async function sendMail(env, email, subject, text, options = {}) {
  const provider = (env.EMAIL_PROVIDER || "resend").toLowerCase();
  const request = provider === "brevo"
    ? brevoRequest(env, email, subject, text, options)
    : resendRequest(env, email, subject, text, options);

  const response = await fetch(request.url, request.init);
  if (!response.ok) {
    const detail = await response.text().catch(() => "");
    throw new Error(`${provider} 发信失败 ${response.status}: ${detail.slice(0, 200)}`);
  }
}

export async function sendLoginCode(env, email, code) {
  const subject = `${code} 是你的果真Server登录验证码`;
  const text = [
    `你的登录验证码是 ${code}，10 分钟内有效。`,
    "",
    `Your GuozhenServer sign-in code is ${code}. It expires in 10 minutes.`,
    "",
    "如果不是你本人操作，请忽略这封邮件。",
    "If you didn't request this, you can safely ignore this email.",
  ].join("\n");
  await sendMail(env, email, subject, text);
}

function resendRequest(env, email, subject, text, options = {}) {
  return {
    url: "https://api.resend.com/emails",
    init: {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.EMAIL_API_KEY}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        from: env.EMAIL_FROM,
        to: [email],
        subject,
        text,
        reply_to: options.replyTo || undefined,
      }),
    },
  };
}

function brevoRequest(env, email, subject, text, options = {}) {
  return {
    url: "https://api.brevo.com/v3/smtp/email",
    init: {
      method: "POST",
      headers: {
        "api-key": env.EMAIL_API_KEY,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        sender: { email: env.EMAIL_FROM, name: "果真Server" },
        to: [{ email }],
        subject,
        textContent: text,
        replyTo: options.replyTo ? { email: options.replyTo } : undefined,
      }),
    },
  };
}
