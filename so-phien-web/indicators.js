"use strict";

function emaSeries(values, period) {
  let previous = null;
  let count = 0;
  let sum = 0;
  const alpha = 2 / (period + 1);
  return values.map(value => {
    if (value === null) return null;
    if (count < period) {
      sum += value;
      count++;
      if (count === period) previous = sum / period;
    } else {
      previous += alpha * (value - previous);
    }
    return previous;
  });
}

function sessionIndicators(bars) {
  const closes = bars.map(bar => bar[4]);
  const sma = [], upper = [], lower = [], rsi = [];
  let gain = 0, loss = 0;
  for (let i = 0; i < closes.length; i++) {
    let mean = null, deviation = null;
    if (i >= 19) {
      const window = closes.slice(i - 19, i + 1);
      mean = window.reduce((sum, price) => sum + price, 0) / 20;
      deviation = Math.sqrt(window.reduce((sum, price) => sum + (price - mean) ** 2, 0) / 20);
    }
    sma.push(mean);
    upper.push(mean === null ? null : mean + 2 * deviation);
    lower.push(mean === null ? null : mean - 2 * deviation);
    if (i > 0) {
      const change = closes[i] - closes[i - 1];
      const up = Math.max(0, change), down = Math.max(0, -change);
      if (i <= 14) {
        gain += up / 14;
        loss += down / 14;
      } else {
        gain = (13 * gain + up) / 14;
        loss = (13 * loss + down) / 14;
      }
    }
    rsi.push(i < 14 ? null : gain + loss === 0 ? 50 : 100 * gain / (gain + loss));
  }
  const fast = emaSeries(closes, 12), slow = emaSeries(closes, 26);
  const macd = fast.map((v, i) => slow[i] === null ? null : v - slow[i]);
  const signal = emaSeries(macd, 9);
  const hist = macd.map((v, i) => signal[i] === null ? null : v - signal[i]);
  return { sma, ema: emaSeries(closes, 9), upper, lower, rsi, macd, signal, hist };
}
