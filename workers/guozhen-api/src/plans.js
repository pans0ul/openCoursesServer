/** 套餐与权益：个人/企业的唯一判定来源。 */

export const DEFAULT_PLAN = "personal_free";

export const PLANS = {
  personal_free: {
    label: "个人免费版",
    type: "personal",
    quota: 1000,
    qps: 2,
    maxKeys: 10,
    price: 0,
  },
  enterprise_free: {
    label: "企业免费版",
    type: "enterprise",
    quota: 10000,
    qps: 10,
    maxKeys: 50,
    price: 0,
  },
  enterprise_pro: {
    label: "企业专业版",
    type: "enterprise",
    quota: 100000,
    qps: 20,
    maxKeys: 100,
    price: 299,
  },
  enterprise_scale: {
    label: "企业旗舰版",
    type: "enterprise",
    quota: 1000000,
    qps: 50,
    maxKeys: 500,
    price: 999,
  },
};

/** 未知/空套餐回退到个人免费版，避免脏数据把额度放大。 */
export function planFor(plan) {
  return PLANS[plan] || PLANS[DEFAULT_PLAN];
}

export function entitlementFor(user) {
  return planFor(user?.plan);
}

export function planLabel(plan) {
  return planFor(plan).label;
}
