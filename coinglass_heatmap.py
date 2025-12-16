"""
COINGLASS HEATMAP - Идеальная реализация тепловой карты ликвидаций
==================================================================

Полностью повторяет визуализацию Coinglass:
1. 2D Grid: Time x Price
2. Цвет = интенсивность ликвидаций (фиолетовый -> голубой -> желтый)
3. Накопление ликвидаций со временем
4. Свечи поверх heatmap
"""

import numpy as np
import pandas as pd
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime, timedelta
import json


@dataclass
class HeatmapConfig:
    """Конфигурация для генерации heatmap."""
    price_bins: int = 150  # Количество ценовых уровней (разрешение по Y)
    time_window: int = 120  # Количество свечей для отображения
    leverages: Tuple[int, ...] = (10, 25, 50, 100)  # Плечи для расчёта ликвидаций
    decay_factor: float = 0.98  # Затухание старых уровней (0.98 = 2% за свечу)
    min_volume_multiplier: float = 0.8  # Минимальный объём для учёта позиции (снижено с 1.3 для захвата больших движений)
    price_padding_pct: float = 0.08  # Отступ по цене (8% выше/ниже)
    smoothing_sigma: float = 1.5  # Сглаживание heatmap


class CoinglassHeatmapGenerator:
    """
    Генератор тепловой карты ликвидаций в стиле Coinglass.
    
    Алгоритм:
    1. Для каждой свечи в истории находим "крупные входы" (высокий объём)
    2. Рассчитываем уровни ликвидации для разных плеч
    3. Отслеживаем "живые" уровни (не ликвидированные)
    4. Накапливаем объёмы на уровнях со временем
    5. Применяем decay для старых уровней
    """
    
    def __init__(self, config: Optional[HeatmapConfig] = None):
        self.config = config or HeatmapConfig()
        
    def generate_heatmap(self, df: pd.DataFrame) -> Dict:
        """
        Генерирует данные для тепловой карты.
        
        Returns:
        {
            'heatmap': {
                'data': [[float]], # 2D матрица [price_bins][time_bins]
                'price_levels': [float],  # Y-ось (цены)
                'timestamps': [str],  # X-ось (время)
                'current_price': float,
                'price_min': float,
                'price_max': float
            },
            'candles': [{open, high, low, close, timestamp}],
            'magnet_levels': [{price, volume, side}],  # Ключевые уровни
            'stats': {...}
        }
        """
        if df is None or len(df) < 50:
            return self._empty_response()
            
        # Подготовка данных
        df = df.copy()
        if 'timestamp' not in df.columns and df.index.name:
            df = df.reset_index()
            
        display_df = df.tail(self.config.time_window).copy()
        
        # Определяем диапазон цен
        price_min = display_df['low'].min() * (1 - self.config.price_padding_pct)
        price_max = display_df['high'].max() * (1 + self.config.price_padding_pct)
        current_price = float(df['close'].iloc[-1])
        
        # Создаём сетку цен
        price_levels = np.linspace(price_min, price_max, self.config.price_bins + 1)
        price_centers = (price_levels[:-1] + price_levels[1:]) / 2
        
        # Матрица heatmap [price_bins x time_bins]
        heatmap_matrix = np.zeros((self.config.price_bins, len(display_df)))
        
        # Словарь "живых" ликвидаций: {price_idx: accumulated_volume}
        live_liquidations = {}
        
        # Средний объём для определения "крупных" входов
        avg_volume = df['volume'].tail(200).mean()
        
        # Идём по каждой свече
        for t_idx in range(len(display_df)):
            # Получаем историю до текущей свечи
            current_candle_idx = len(df) - len(display_df) + t_idx
            history = df.iloc[:current_candle_idx + 1]
            
            current_candle = display_df.iloc[t_idx]
            candle_high = current_candle['high']
            candle_low = current_candle['low']
            
            # 1. Удаляем ликвидированные позиции
            liquidated_prices = []
            for price_idx, data in list(live_liquidations.items()):
                price = price_centers[price_idx]
                
                # Добавляем буфер (0.1%), чтобы не удалять ликвидацию при легком касании (например тенью)
                # Это позволит "выжить" уровням, которые цена едва задела
                buffer_pct = 0.001
                
                if data['side'] == 'LONG' and candle_low <= price * (1 - buffer_pct):
                    liquidated_prices.append(price_idx)
                elif data['side'] == 'SHORT' and candle_high >= price * (1 + buffer_pct):
                    liquidated_prices.append(price_idx)
            
            for price_idx in liquidated_prices:
                del live_liquidations[price_idx]
            
            # 2. Добавляем новые ликвидации от текущей свечи
            if current_candle['volume'] > avg_volume * self.config.min_volume_multiplier:
                entry_price = float(current_candle['close'])
                is_bullish = current_candle['close'] > current_candle['open']
                volume = float(current_candle['volume'])
                
                for leverage in self.config.leverages:
                    liq_distance = 1.0 / leverage
                    
                    if is_bullish:
                        # Лонги - ликвидация внизу
                        liq_price = entry_price * (1 - liq_distance)
                        if liq_price > price_min and liq_price < current_price:
                            price_idx = np.searchsorted(price_centers, liq_price)
                            if 0 <= price_idx < self.config.price_bins:
                                vol_weight = volume * (leverage / 10) * 0.001
                                if price_idx not in live_liquidations:
                                    live_liquidations[price_idx] = {'volume': 0, 'side': 'LONG'}
                                live_liquidations[price_idx]['volume'] += vol_weight
                    else:
                        # Шорты - ликвидация вверху
                        liq_price = entry_price * (1 + liq_distance)
                        if liq_price < price_max and liq_price > current_price:
                            price_idx = np.searchsorted(price_centers, liq_price)
                            if 0 <= price_idx < self.config.price_bins:
                                vol_weight = volume * (leverage / 10) * 0.001
                                if price_idx not in live_liquidations:
                                    live_liquidations[price_idx] = {'volume': 0, 'side': 'SHORT'}
                                live_liquidations[price_idx]['volume'] += vol_weight
            
            # 3. Применяем decay к существующим уровням
            for price_idx in live_liquidations:
                live_liquidations[price_idx]['volume'] *= self.config.decay_factor
                
            # 4. Заполняем столбец heatmap
            for price_idx, data in live_liquidations.items():
                if 0 <= price_idx < self.config.price_bins:
                    heatmap_matrix[price_idx, t_idx] = data['volume']
        
        # Применяем гауссово сглаживание
        heatmap_matrix = self._apply_smoothing(heatmap_matrix)
        
        # Нормализуем для визуализации
        max_val = heatmap_matrix.max()
        if max_val > 0:
            heatmap_matrix = heatmap_matrix / max_val
        
        # Находим "магнитные" уровни (максимальная концентрация)
        magnet_levels = self._find_magnet_levels(
            heatmap_matrix, price_centers, live_liquidations, current_price
        )
        
        # Формируем свечные данные
        candles = self._format_candles(display_df)
        
        # Формируем timestamps
        timestamps = self._format_timestamps(display_df)
        
        return {
            'heatmap': {
                'data': heatmap_matrix.tolist(),
                'price_levels': price_centers.tolist(),
                'timestamps': timestamps,
                'current_price': current_price,
                'price_min': price_min,
                'price_max': price_max
            },
            'candles': candles,
            'magnet_levels': magnet_levels,
            'stats': {
                'total_long_liquidations': sum(
                    d['volume'] for d in live_liquidations.values() if d['side'] == 'LONG'
                ),
                'total_short_liquidations': sum(
                    d['volume'] for d in live_liquidations.values() if d['side'] == 'SHORT'
                ),
                'dominant_side': 'LONG' if sum(
                    d['volume'] for d in live_liquidations.values() if d['side'] == 'LONG'
                ) > sum(
                    d['volume'] for d in live_liquidations.values() if d['side'] == 'SHORT'
                ) else 'SHORT'
            }
        }
    
    def _apply_smoothing(self, matrix: np.ndarray) -> np.ndarray:
        """Применяет гауссово сглаживание к матрице."""
        try:
            from scipy.ndimage import gaussian_filter
            return gaussian_filter(matrix, sigma=self.config.smoothing_sigma)
        except ImportError:
            # Простое сглаживание без scipy
            kernel_size = 3
            kernel = np.ones((kernel_size, kernel_size)) / (kernel_size ** 2)
            result = np.zeros_like(matrix)
            pad = kernel_size // 2
            padded = np.pad(matrix, pad, mode='edge')
            for i in range(matrix.shape[0]):
                for j in range(matrix.shape[1]):
                    result[i, j] = np.sum(
                        padded[i:i+kernel_size, j:j+kernel_size] * kernel
                    )
            return result
    
    def _find_magnet_levels(
        self, 
        matrix: np.ndarray, 
        price_levels: np.ndarray,
        live_liquidations: Dict,
        current_price: float
    ) -> List[Dict]:
        """Находит ключевые уровни-магниты для цены."""
        magnets = []
        
        # Суммируем по времени для каждого ценового уровня
        price_totals = matrix.sum(axis=1)
        
        # Находим локальные максимумы
        for i in range(1, len(price_totals) - 1):
            if price_totals[i] > price_totals[i-1] and price_totals[i] > price_totals[i+1]:
                if price_totals[i] > 0.1:  # Минимальный порог
                    price = price_levels[i]
                    side = 'LONG' if price < current_price else 'SHORT'
                    magnets.append({
                        'price': float(price),
                        'intensity': float(price_totals[i]),
                        'side': side,
                        'distance_pct': abs(price - current_price) / current_price * 100
                    })
        
        # Сортируем по интенсивности и берём топ-5
        magnets.sort(key=lambda x: x['intensity'], reverse=True)
        return magnets[:5]
    
    def _format_candles(self, df: pd.DataFrame) -> List[Dict]:
        """Форматирует свечные данные для фронтенда."""
        candles = []
        for idx, row in df.iterrows():
            candles.append({
                'open': float(row['open']),
                'high': float(row['high']),
                'low': float(row['low']),
                'close': float(row['close']),
                'volume': float(row['volume']),
                'timestamp': str(idx) if not isinstance(idx, (int, float)) else str(row.get('timestamp', idx))
            })
        return candles
    
    def _format_timestamps(self, df: pd.DataFrame) -> List[str]:
        """Форматирует временные метки."""
        timestamps = []
        for idx in df.index:
            if isinstance(idx, (pd.Timestamp, datetime)):
                timestamps.append(idx.strftime('%m-%d %H:%M'))
            else:
                timestamps.append(str(idx))
        return timestamps
    
    def _empty_response(self) -> Dict:
        """Возвращает пустой ответ."""
        return {
            'heatmap': {
                'data': [],
                'price_levels': [],
                'timestamps': [],
                'current_price': 0,
                'price_min': 0,
                'price_max': 0
            },
            'candles': [],
            'magnet_levels': [],
            'stats': {}
        }


class RealTimeLiquidationTracker:
    """
    Отслеживает ликвидации в реальном времени.
    Интегрируется с основным ботом для получения лучших сигналов.
    """
    
    def __init__(self):
        self.generator = CoinglassHeatmapGenerator()
        self.cached_data = {}
        self.last_update = {}
        
    def get_liquidation_analysis(self, df: pd.DataFrame, symbol: str) -> Dict:
        """
        Получает полный анализ ликвидаций для торговых решений.
        
        Returns:
        {
            'bias': 'LONG' / 'SHORT' / 'NEUTRAL',
            'confidence': 0-1,
            'nearest_liquidation': {price, side, volume},
            'magnet_target': float,  # Куда скорее всего пойдёт цена
            'warning': str  # Предупреждение если мы близко к крупным ликвидациям
        }
        """
        heatmap_data = self.generator.generate_heatmap(df)
        
        current_price = heatmap_data['heatmap']['current_price']
        magnets = heatmap_data['magnet_levels']
        stats = heatmap_data['stats']
        
        if not magnets:
            return {
                'bias': 'NEUTRAL',
                'confidence': 0.3,
                'nearest_liquidation': None,
                'magnet_target': current_price,
                'warning': None
            }
        
        # Анализируем ближайшие уровни
        nearest_above = [m for m in magnets if m['price'] > current_price]
        nearest_below = [m for m in magnets if m['price'] < current_price]
        
        nearest_above.sort(key=lambda x: x['price'])
        nearest_below.sort(key=lambda x: x['price'], reverse=True)
        
        # Определяем bias на основе того, где больше ликвидаций
        long_intensity = sum(m['intensity'] for m in magnets if m['side'] == 'LONG')
        short_intensity = sum(m['intensity'] for m in magnets if m['side'] == 'SHORT')
        
        if short_intensity > long_intensity * 1.3:
            # Больше шорт ликвидаций вверху - цена пойдёт вверх собирать их
            bias = 'LONG'
            confidence = min(0.85, 0.5 + (short_intensity - long_intensity) * 0.1)
            magnet_target = nearest_above[0]['price'] if nearest_above else current_price * 1.01
        elif long_intensity > short_intensity * 1.3:
            # Больше лонг ликвидаций внизу - цена пойдёт вниз собирать их
            bias = 'SHORT'
            confidence = min(0.85, 0.5 + (long_intensity - short_intensity) * 0.1)
            magnet_target = nearest_below[0]['price'] if nearest_below else current_price * 0.99
        else:
            bias = 'NEUTRAL'
            confidence = 0.4
            magnet_target = current_price
        
        # Предупреждение если мы близко к крупным ликвидациям
        warning = None
        for m in magnets:
            if m['distance_pct'] < 1.0 and m['intensity'] > 0.5:
                warning = f"⚠️ Крупные {m['side']} ликвидации на {m['price']:.2f} ({m['distance_pct']:.1f}% от цены)"
                break
        
        return {
            'bias': bias,
            'confidence': confidence,
            'nearest_liquidation': nearest_above[0] if nearest_above else (nearest_below[0] if nearest_below else None),
            'magnet_target': magnet_target,
            'warning': warning,
            'stats': stats
        }
    
    def get_heatmap_for_display(self, df: pd.DataFrame, symbol: str) -> Dict:
        """Получает данные heatmap для отображения в дашборде."""
        # Кэширование
        cache_key = f"{symbol}_{len(df)}"
        now = datetime.now()
        
        if cache_key in self.cached_data:
            last_update = self.last_update.get(cache_key, datetime.min)
            if (now - last_update).seconds < 30:  # Кэш на 30 секунд
                return self.cached_data[cache_key]
        
        data = self.generator.generate_heatmap(df)
        self.cached_data[cache_key] = data
        self.last_update[cache_key] = now
        
        return data


# Глобальный экземпляр для использования в боте
liquidation_tracker = RealTimeLiquidationTracker()


def get_liquidation_heatmap(df: pd.DataFrame, symbol: str = "BTCUSDT") -> Dict:
    """Удобная функция для получения heatmap данных."""
    return liquidation_tracker.get_heatmap_for_display(df, symbol)


def get_liquidation_signal(df: pd.DataFrame, symbol: str = "BTCUSDT") -> Dict:
    """Удобная функция для получения торгового сигнала на основе ликвидаций."""
    return liquidation_tracker.get_liquidation_analysis(df, symbol)


# ============================================================================
# TEST
# ============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("🔥 COINGLASS HEATMAP GENERATOR TEST")
    print("=" * 60)
    
    try:
        from binance.client import Client
        
        client = Client()
        
        # Загружаем данные BTC
        klines = client.futures_klines(
            symbol="BTCUSDT",
            interval="15m",
            limit=500
        )
        
        df = pd.DataFrame(klines, columns=[
            'timestamp', 'open', 'high', 'low', 'close', 'volume',
            'close_time', 'quote_volume', 'trades', 'taker_buy_base',
            'taker_buy_quote', 'ignore'
        ])
        
        for col in ['open', 'high', 'low', 'close', 'volume']:
            df[col] = df[col].astype(float)
        
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
        df.set_index('timestamp', inplace=True)
        
        # Генерируем heatmap
        generator = CoinglassHeatmapGenerator()
        result = generator.generate_heatmap(df)
        
        print(f"\n📊 Heatmap Generated:")
        print(f"   Matrix size: {len(result['heatmap']['data'])} x {len(result['heatmap']['data'][0]) if result['heatmap']['data'] else 0}")
        print(f"   Price range: ${result['heatmap']['price_min']:.2f} - ${result['heatmap']['price_max']:.2f}")
        print(f"   Current price: ${result['heatmap']['current_price']:.2f}")
        print(f"   Candles: {len(result['candles'])}")
        
        print(f"\n🧲 Magnet Levels:")
        for m in result['magnet_levels']:
            print(f"   ${m['price']:.2f} ({m['side']}) - Intensity: {m['intensity']:.2f}, Distance: {m['distance_pct']:.1f}%")
        
        print(f"\n📈 Stats:")
        print(f"   Total LONG liquidations: {result['stats']['total_long_liquidations']:.2f}")
        print(f"   Total SHORT liquidations: {result['stats']['total_short_liquidations']:.2f}")
        print(f"   Dominant side: {result['stats']['dominant_side']}")
        
        # Тест сигнала
        signal = get_liquidation_signal(df)
        print(f"\n🎯 Trading Signal:")
        print(f"   Bias: {signal['bias']}")
        print(f"   Confidence: {signal['confidence']:.1%}")
        print(f"   Magnet Target: ${signal['magnet_target']:.2f}")
        if signal['warning']:
            print(f"   Warning: {signal['warning']}")
            
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()






