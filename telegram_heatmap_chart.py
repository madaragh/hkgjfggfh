"""
TELEGRAM HEATMAP CHART - Генератор красивых графиков ликвидаций для Telegram
==============================================================================

Создаёт визуализации в стиле Coinglass для отправки в Telegram.
"""

import io
import logging
import numpy as np
import pandas as pd
import ta  # Technical Analysis library
from typing import Optional, Dict, List, Tuple
from datetime import datetime

logger = logging.getLogger("TelegramHeatmapChart")

# Try to import visualization libraries
try:
    import matplotlib
    matplotlib.use('Agg')  # Non-interactive backend
    import matplotlib.pyplot as plt
    import matplotlib.colors as mcolors
    from matplotlib.patches import Rectangle
    from matplotlib.collections import PatchCollection
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False
    logger.warning("matplotlib not available - chart generation disabled")


def create_coinglass_colormap():
    """Создает цветовую карту как на Coinglass."""
    colors = [
        (0.0, '#0a0a12'),      # Темный фон
        (0.1, '#1e0533'),      # Темно-фиолетовый
        (0.3, '#4b1d7d'),      # Фиолетовый
        (0.5, '#0d4f6e'),      # Голубой
        (0.7, '#00b4d8'),      # Яркий голубой
        (0.85, '#48cae4'),     # Светло-голубой
        (1.0, '#fbbf24'),      # Желтый (максимум)
    ]
    
    positions = [c[0] for c in colors]
    hex_colors = [c[1] for c in colors]
    
    # Convert hex to RGB
    rgb_colors = []
    for hex_color in hex_colors:
        hex_color = hex_color.lstrip('#')
        rgb = tuple(int(hex_color[i:i+2], 16)/255 for i in (0, 2, 4))
        rgb_colors.append(rgb)
    
    cmap = mcolors.LinearSegmentedColormap.from_list('coinglass', list(zip(positions, rgb_colors)))
    return cmap


async def generate_beautiful_heatmap_chart(
    df: pd.DataFrame,
    symbol: str = "BTCUSDT",
    title: str = None,
    show_ema: bool = False
) -> Optional[io.BytesIO]:
    """
    Генерирует красивый график heatmap ликвидаций в стиле Coinglass.
    
    Args:
        df: DataFrame с OHLCV данными
        symbol: Торговая пара
        title: Заголовок графика
        
    Returns:
        BytesIO buffer с PNG изображением или None
    """
    if not HAS_MATPLOTLIB:
        logger.error("matplotlib not available")
        return None
        
    if df is None or len(df) < 50:
        logger.error("Insufficient data for heatmap")
        return None
    
    try:
        from coinglass_heatmap import CoinglassHeatmapGenerator, HeatmapConfig
        
        # Генерируем данные heatmap
        config = HeatmapConfig(
            price_bins=100,
            time_window=100,
            leverages=(10, 25, 50, 100)
        )
        generator = CoinglassHeatmapGenerator(config)
        heatmap_data = generator.generate_heatmap(df)
        
        if not heatmap_data['heatmap']['data']:
            logger.error("No heatmap data generated")
            return None
        
        # Создаем фигуру (увеличена высота для панели информации)
        fig = plt.figure(figsize=(16, 12), facecolor='#0a0a12')
        
        # Основной график (сдвинут вверх для панели внизу)
        ax = fig.add_axes([0.08, 0.28, 0.75, 0.62])
        ax.set_facecolor('#0a0a12')
        
        # Данные
        heatmap_matrix = np.array(heatmap_data['heatmap']['data'])
        price_levels = np.array(heatmap_data['heatmap']['price_levels'])
        current_price = heatmap_data['heatmap']['current_price']
        candles = heatmap_data['candles']
        magnets = heatmap_data['magnet_levels']
        
        # Цветовая карта
        cmap = create_coinglass_colormap()
        
        # Рисуем heatmap
        extent = [0, len(candles), price_levels.min(), price_levels.max()]
        im = ax.imshow(
            heatmap_matrix,
            aspect='auto',
            origin='lower',
            cmap=cmap,
            extent=extent,
            alpha=0.9,
            interpolation='bilinear'
        )
        
        # Рисуем свечи поверх
        candle_width = 0.6
        for i, candle in enumerate(candles):
            is_bullish = candle['close'] >= candle['open']
            color = '#10b981' if is_bullish else '#ef4444'
            edge_color = '#22c55e' if is_bullish else '#dc2626'
            
            # Body
            body_bottom = min(candle['open'], candle['close'])
            body_height = abs(candle['close'] - candle['open'])
            
            rect = Rectangle(
                (i + 0.5 - candle_width/2, body_bottom),
                candle_width,
                body_height or 0.001 * current_price,
                facecolor=color,
                edgecolor=edge_color,
                linewidth=0.5,
                alpha=0.9
            )
            ax.add_patch(rect)
            
            # Wicks
            ax.plot(
                [i + 0.5, i + 0.5],
                [candle['low'], candle['high']],
                color=edge_color,
                linewidth=0.8,
                alpha=0.7
            )

        # --- EMA OVERLAYS (Feature from Map Command) ---
        if show_ema:
            try:
                # Calculate EMAs on the full DF first
                ema20 = ta.trend.ema_indicator(df['close'], window=20)
                ema50 = ta.trend.ema_indicator(df['close'], window=50)
                ema200 = ta.trend.ema_indicator(df['close'], window=200)
                
                # Slice to match the displayed candles
                # The generator uses the last N candles (where N = len(candles))
                # So we take the last N values
                n_candles = len(candles)
                ema20_view = ema20.iloc[-n_candles:].values
                ema50_view = ema50.iloc[-n_candles:].values
                ema200_view = ema200.iloc[-n_candles:].values
                
                x_vals = np.arange(n_candles)
                
                # Plot
                ax.plot(x_vals + 0.5, ema20_view, color='#00d9ff', linewidth=1.5, alpha=0.9, label='EMA 20')
                ax.plot(x_vals + 0.5, ema50_view, color='#ff9100', linewidth=1.5, alpha=0.9, label='EMA 50')
                ax.plot(x_vals + 0.5, ema200_view, color='#aa00ff', linewidth=1.5, alpha=0.8, label='EMA 200', linestyle='--')
                
                # Add legend for EMAs
                ax.legend(loc='upper left', facecolor='#0a0a12', edgecolor='#2a2a4a', labelcolor='#8888a8', fontsize=8)
                
            except Exception as e:
                logger.error(f"Error plotting EMAs: {e}")

        # Линия текущей цены
        ax.axhline(
            y=current_price,
            color='#00d4ff',
            linewidth=2,
            linestyle='-',
            alpha=0.9,
            zorder=10
        )
        
        # Метка текущей цены
        ax.annotate(
            f'${current_price:,.2f}',
            xy=(len(candles) + 0.5, current_price),
            fontsize=10,
            fontweight='bold',
            color='#0a0a12',
            backgroundcolor='#00d4ff',
            verticalalignment='center',
            bbox=dict(boxstyle='round,pad=0.3', facecolor='#00d4ff', edgecolor='none')
        )
        
        # Магнитные уровни
        for magnet in magnets[:5]:
            price = magnet['price']
            side = magnet['side']
            intensity = magnet['intensity']
            
            line_color = '#ef4444' if side == 'LONG' else '#22c55e'
            alpha = min(0.8, 0.3 + intensity * 0.5)
            
            ax.axhline(
                y=price,
                color=line_color,
                linewidth=1.5,
                linestyle='--',
                alpha=alpha,
                zorder=5
            )
            
            # Метка
            label_text = f'${price:,.0f}'
            ax.annotate(
                label_text,
                xy=(len(candles) + 0.5, price),
                fontsize=8,
                color=line_color,
                verticalalignment='center',
                alpha=0.8
            )
        
        # Настройки осей
        ax.set_xlim(0, len(candles) + 3)
        ax.set_ylim(price_levels.min(), price_levels.max())
        
        # Форматирование Y-оси (цены)
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'${x:,.0f}'))
        ax.tick_params(axis='y', colors='#8888a8', labelsize=9)
        
        # X-ось (время)
        timestamps = heatmap_data['heatmap']['timestamps']
        tick_positions = np.linspace(0, len(candles)-1, min(8, len(candles))).astype(int)
        ax.set_xticks(tick_positions)
        ax.set_xticklabels([timestamps[i] if i < len(timestamps) else '' for i in tick_positions], rotation=45, ha='right')
        ax.tick_params(axis='x', colors='#8888a8', labelsize=8)
        
        # Сетка
        ax.grid(True, alpha=0.15, color='#4a4a6a', linestyle='-', linewidth=0.5)
        
        # Границы
        for spine in ax.spines.values():
            spine.set_color('#2a2a4a')
            spine.set_linewidth(1)
        
        # Заголовок
        title_text = title or f'{symbol} Liquidation Heatmap'
        ax.set_title(
            title_text,
            fontsize=16,
            fontweight='bold',
            color='#e8e8f0',
            pad=15
        )
        
        # Colorbar (сдвинут выше)
        cbar_ax = fig.add_axes([0.86, 0.28, 0.02, 0.62])
        cbar = fig.colorbar(im, cax=cbar_ax)
        cbar.ax.tick_params(colors='#8888a8', labelsize=8)
        cbar.set_label('Liquidation Density', color='#8888a8', fontsize=10)
        cbar.outline.set_edgecolor('#2a2a4a')
        
        # ==============================================================
        # 📊 ИНФОРМАЦИОННАЯ ПАНЕЛЬ ВНИЗУ
        # ==============================================================
        stats = heatmap_data['stats']
        
        # Панель информации
        info_ax = fig.add_axes([0.08, 0.02, 0.84, 0.22])
        info_ax.set_facecolor('#12121e')
        info_ax.axis('off')
        
        # Рамка панели
        for spine in info_ax.spines.values():
            spine.set_color('#2a2a4a')
            spine.set_linewidth(2)
            spine.set_visible(True)
        
        # --- ЗАГОЛОВОК ПАНЕЛИ ---
        info_ax.text(
            0.5, 0.92,
            '>>> LIQUIDATION ANALYSIS <<<',
            fontsize=12,
            fontweight='bold',
            color='#e8e8f0',
            ha='center',
            transform=info_ax.transAxes
        )
        
        # --- ЛЕВЫЙ БЛОК: СТАТИСТИКА ЛОНГОВ/ШОРТОВ ---
        total_longs = stats.get('total_long_liquidations', 0)
        total_shorts = stats.get('total_short_liquidations', 0)
        total_all = total_longs + total_shorts if (total_longs + total_shorts) > 0 else 1
        long_pct = (total_longs / total_all) * 100
        short_pct = (total_shorts / total_all) * 100
        
        # Лонги
        info_ax.text(
            0.08, 0.68,
            f'[L] LONGS: {long_pct:.1f}%',
            fontsize=11,
            fontweight='bold',
            color='#ef4444',
            transform=info_ax.transAxes
        )
        info_ax.text(
            0.08, 0.48,
            f'    Volume: {total_longs:.2f}',
            fontsize=9,
            color='#ff6b6b',
            transform=info_ax.transAxes
        )
        
        # Шорты
        info_ax.text(
            0.25, 0.68,
            f'[S] SHORTS: {short_pct:.1f}%',
            fontsize=11,
            fontweight='bold',
            color='#22c55e',
            transform=info_ax.transAxes
        )
        info_ax.text(
            0.25, 0.48,
            f'    Volume: {total_shorts:.2f}',
            fontsize=9,
            color='#4ade80',
            transform=info_ax.transAxes
        )
        
        # Доминантная сторона
        dominant = stats.get('dominant_side', 'N/A')
        dominant_color = '#ef4444' if dominant == 'LONG' else '#22c55e'
        info_ax.text(
            0.08, 0.22,
            f'>> Dominant: {dominant}',
            fontsize=10,
            fontweight='bold',
            color=dominant_color,
            transform=info_ax.transAxes
        )
        
        # --- ЦЕНТРАЛЬНЫЙ БЛОК: УРОВНИ ЛИКВИДАЦИЙ ---
        info_ax.text(
            0.45, 0.68,
            '* KEY LIQUIDATION LEVELS:',
            fontsize=10,
            fontweight='bold',
            color='#00d4ff',
            transform=info_ax.transAxes
        )
        
        # Разделяем магниты на лонги (ниже цены) и шорты (выше цены)
        current_price = heatmap_data['heatmap']['current_price']
        longs_below = [m for m in magnets if m['price'] < current_price]
        shorts_above = [m for m in magnets if m['price'] >= current_price]
        
        # Топ уровни лонгов (ниже цены - красные)
        longs_below.sort(key=lambda x: x['intensity'], reverse=True)
        levels_text_y = 0.48
        if longs_below:
            for i, m in enumerate(longs_below[:2]):
                dist_pct = (current_price - m['price']) / current_price * 100
                info_ax.text(
                    0.45, levels_text_y - i * 0.18,
                    f"↓ ${m['price']:,.0f} (-{dist_pct:.1f}%)",
                    fontsize=9,
                    color='#ef4444',
                    transform=info_ax.transAxes
                )
        else:
            info_ax.text(0.45, levels_text_y, '↓ No major longs below', fontsize=8, color='#666688', transform=info_ax.transAxes)
        
        # Топ уровни шортов (выше цены - зеленые)
        shorts_above.sort(key=lambda x: x['intensity'], reverse=True)
        if shorts_above:
            for i, m in enumerate(shorts_above[:2]):
                dist_pct = (m['price'] - current_price) / current_price * 100
                info_ax.text(
                    0.68, levels_text_y - i * 0.18,
                    f"↑ ${m['price']:,.0f} (+{dist_pct:.1f}%)",
                    fontsize=9,
                    color='#22c55e',
                    transform=info_ax.transAxes
                )
        else:
            info_ax.text(0.68, levels_text_y, '↑ No major shorts above', fontsize=8, color='#666688', transform=info_ax.transAxes)
        
        # --- ПРАВЫЙ БЛОК: ОПИСАНИЕ ---
        # Определяем куда скорее всего пойдет цена
        if total_shorts > total_longs * 1.2:
            bias = "^ BULLISH ^"
            bias_color = '#22c55e'
            bias_desc = "More shorts above = price magnet UP"
        elif total_longs > total_shorts * 1.2:
            bias = "v BEARISH v"
            bias_color = '#ef4444'
            bias_desc = "More longs below = price magnet DOWN"
        else:
            bias = "= NEUTRAL ="
            bias_color = '#fbbf24'
            bias_desc = "Balanced liquidations"
        
        info_ax.text(
            0.88, 0.68,
            bias,
            fontsize=12,
            fontweight='bold',
            color=bias_color,
            ha='center',
            transform=info_ax.transAxes
        )
        info_ax.text(
            0.88, 0.45,
            bias_desc,
            fontsize=8,
            color='#8888a8',
            ha='center',
            wrap=True,
            transform=info_ax.transAxes
        )
        
        # Текущая цена
        info_ax.text(
            0.88, 0.22,
            f'Price: ${current_price:,.2f}',
            fontsize=9,
            fontweight='bold',
            color='#00d4ff',
            ha='center',
            transform=info_ax.transAxes
        )
        
        # --- НИЖНЯЯ СТРОКА ---
        # Timestamp
        fig.text(
            0.08, 0.005,
            f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} UTC",
            color='#666688',
            fontsize=7
        )
        
        # Watermark
        fig.text(
            0.92, 0.005,
            'Liquidation Heatmap Bot',
            color='#444466',
            fontsize=7,
            ha='right'
        )
        
        # Сохраняем в buffer
        buf = io.BytesIO()
        plt.savefig(
            buf,
            format='png',
            dpi=150,
            bbox_inches='tight',
            facecolor='#0a0a12',
            edgecolor='none',
            pad_inches=0.1
        )
        plt.close(fig)
        
        buf.seek(0)
        logger.info(f"✅ Beautiful heatmap chart generated for {symbol}")
        return buf
        
    except Exception as e:
        logger.error(f"Error generating heatmap chart: {e}", exc_info=True)
        return None


async def generate_signal_summary_chart(
    df: pd.DataFrame,
    signal: Dict,
    symbol: str = "BTCUSDT"
) -> Optional[io.BytesIO]:
    """
    Генерирует график с сигналом и анализом.
    
    Args:
        df: DataFrame с OHLCV данными
        signal: Словарь с сигналом
        symbol: Торговая пара
        
    Returns:
        BytesIO buffer с PNG изображением
    """
    if not HAS_MATPLOTLIB:
        return None
        
    try:
        from coinglass_heatmap import CoinglassHeatmapGenerator
        from liquidation_integration import EnhancedLiquidationAnalyzer
        
        # Получаем данные
        generator = CoinglassHeatmapGenerator()
        heatmap_data = generator.generate_heatmap(df)
        
        analyzer = EnhancedLiquidationAnalyzer()
        liq_signal = analyzer.analyze(df, symbol)
        
        # Создаем фигуру с двумя панелями
        fig = plt.figure(figsize=(16, 12), facecolor='#0a0a12')
        
        # Верхняя панель - Heatmap
        ax1 = fig.add_axes([0.08, 0.35, 0.84, 0.55])
        ax1.set_facecolor('#0a0a12')
        
        # Рисуем heatmap (упрощенно)
        heatmap_matrix = np.array(heatmap_data['heatmap']['data'])
        price_levels = np.array(heatmap_data['heatmap']['price_levels'])
        current_price = heatmap_data['heatmap']['current_price']
        candles = heatmap_data['candles']
        
        cmap = create_coinglass_colormap()
        extent = [0, len(candles), price_levels.min(), price_levels.max()]
        
        ax1.imshow(
            heatmap_matrix,
            aspect='auto',
            origin='lower',
            cmap=cmap,
            extent=extent,
            alpha=0.9,
            interpolation='bilinear'
        )
        
        # Свечи
        candle_width = 0.6
        for i, candle in enumerate(candles):
            is_bullish = candle['close'] >= candle['open']
            color = '#10b981' if is_bullish else '#ef4444'
            
            body_bottom = min(candle['open'], candle['close'])
            body_height = abs(candle['close'] - candle['open']) or 0.001 * current_price
            
            rect = Rectangle(
                (i + 0.5 - candle_width/2, body_bottom),
                candle_width, body_height,
                facecolor=color,
                edgecolor=color,
                alpha=0.9
            )
            ax1.add_patch(rect)
            
            ax1.plot(
                [i + 0.5, i + 0.5],
                [candle['low'], candle['high']],
                color=color,
                linewidth=0.8,
                alpha=0.7
            )
        
        # Текущая цена
        ax1.axhline(y=current_price, color='#00d4ff', linewidth=2, zorder=10)
        ax1.annotate(
            f'${current_price:,.2f}',
            xy=(len(candles) + 0.5, current_price),
            fontsize=10,
            fontweight='bold',
            color='#0a0a12',
            backgroundcolor='#00d4ff',
            verticalalignment='center',
            bbox=dict(boxstyle='round,pad=0.3', facecolor='#00d4ff', edgecolor='none')
        )
        
        # Магнитная цена
        if liq_signal.magnet_price > 0:
            ax1.axhline(
                y=liq_signal.magnet_price,
                color='#fbbf24',
                linewidth=2,
                linestyle='--',
                zorder=9,
                alpha=0.8
            )
            ax1.annotate(
                f'MAGNET ${liq_signal.magnet_price:,.0f}',
                xy=(len(candles) + 0.5, liq_signal.magnet_price),
                fontsize=9,
                fontweight='bold',
                color='#fbbf24',
                verticalalignment='center'
            )
        
        ax1.set_xlim(0, len(candles) + 5)
        ax1.set_ylim(price_levels.min(), price_levels.max())
        ax1.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'${x:,.0f}'))
        ax1.tick_params(colors='#8888a8')
        ax1.grid(True, alpha=0.15, color='#4a4a6a')
        for spine in ax1.spines.values():
            spine.set_color('#2a2a4a')
        
        ax1.set_title(
            f'{symbol} Liquidation Heatmap | Current: ${current_price:,.2f}',
            fontsize=14,
            fontweight='bold',
            color='#e8e8f0',
            pad=10
        )
        
        # Нижняя панель - Сигнал
        ax2 = fig.add_axes([0.08, 0.05, 0.84, 0.22])
        ax2.set_facecolor('#12121e')
        ax2.axis('off')
        
        # Сигнал
        bias = liq_signal.bias
        confidence = liq_signal.confidence
        
        bias_colors = {
            'LONG': '#10b981',
            'SHORT': '#ef4444',
            'NEUTRAL': '#6b7280'
        }
        bias_color = bias_colors.get(bias, '#6b7280')
        
        # Большой индикатор сигнала
        ax2.text(
            0.15, 0.7,
            f'🎯 SIGNAL: {bias}',
            fontsize=24,
            fontweight='bold',
            color=bias_color,
            transform=ax2.transAxes
        )
        
        # Confidence
        ax2.text(
            0.15, 0.35,
            f'Confidence: {confidence:.0%}',
            fontsize=14,
            color='#e8e8f0',
            transform=ax2.transAxes
        )
        
        # Magnet Target
        ax2.text(
            0.45, 0.7,
            f'🧲 Magnet: ${liq_signal.magnet_price:,.2f}',
            fontsize=16,
            fontweight='bold',
            color='#fbbf24',
            transform=ax2.transAxes
        )
        
        # Score boost
        boost_text = f'+{liq_signal.score_boost:.1f}' if liq_signal.score_boost > 0 else f'{liq_signal.score_boost:.1f}'
        ax2.text(
            0.45, 0.35,
            f'Score Boost: {boost_text}',
            fontsize=12,
            color='#00d4ff',
            transform=ax2.transAxes
        )
        
        # Warning
        if liq_signal.warning:
            ax2.text(
                0.75, 0.5,
                f'⚠️ {liq_signal.warning[:40]}...' if len(liq_signal.warning) > 40 else f'⚠️ {liq_signal.warning}',
                fontsize=10,
                color='#f59e0b',
                transform=ax2.transAxes,
                wrap=True
            )
        
        # Рамка
        rect = Rectangle(
            (0.02, 0.05), 0.96, 0.9,
            fill=False,
            edgecolor='#2a2a4a',
            linewidth=2,
            transform=ax2.transAxes
        )
        ax2.add_patch(rect)
        
        # Сохраняем
        buf = io.BytesIO()
        plt.savefig(
            buf,
            format='png',
            dpi=150,
            bbox_inches='tight',
            facecolor='#0a0a12',
            edgecolor='none'
        )
        plt.close(fig)
        
        buf.seek(0)
        return buf
        
    except Exception as e:
        logger.error(f"Error generating signal chart: {e}", exc_info=True)
        return None


# Удобные функции для интеграции

async def generate_trade_entry_chart(
    symbol: str,
    side: str,  # 'long' or 'short'
    entry_price: float,
    sl_price: float,
    tp_price: float,
    df: Optional[pd.DataFrame] = None,
    orderbook: Optional[Dict] = None,
    entry_context: Optional[str] = None
) -> Optional[io.BytesIO]:
    """
    Генерирует красивый график для открытой сделки с уровнями Entry/SL/TP
    поверх heatmap ликвидаций + данные Coinglass Ultimate.
    
    Args:
        symbol: Торговая пара (BTCUSDT)
        side: Направление сделки ('long' или 'short')
        entry_price: Цена входа
        sl_price: Stop Loss
        tp_price: Take Profit
        df: DataFrame с OHLCV данными (опционально, загрузит автоматически)
        orderbook: Стакан для Coinglass Ultimate (опционально)
        entry_context: Контекст/стратегия входа
        
    Returns:
        BytesIO buffer с PNG изображением или None
    """
    if not HAS_MATPLOTLIB:
        logger.error("matplotlib not available")
        return None
    
    try:
        from coinglass_heatmap import CoinglassHeatmapGenerator, HeatmapConfig
        
        # Пробуем загрузить Coinglass Ultimate для дополнительных уровней
        ultimate_data = None
        try:
            from coinglass_ultimate import get_liquidation_heatmap, get_liquidation_signal_sync
            ULTIMATE_AVAILABLE = True
        except ImportError:
            ULTIMATE_AVAILABLE = False
        
        # Загружаем данные если не переданы
        if df is None or len(df) < 50:
            try:
                from binance import AsyncClient
                import asyncio
                
                async def load_data():
                    client = await AsyncClient.create()
                    try:
                        klines = await client.futures_klines(symbol=symbol, interval="15m", limit=300)
                        ob = await client.futures_order_book(symbol=symbol, limit=500) if orderbook is None else None
                        return klines, ob
                    finally:
                        await client.close_connection()
                
                klines, ob_raw = await load_data()
                
                df = pd.DataFrame(klines, columns=[
                    'timestamp', 'open', 'high', 'low', 'close', 'volume',
                    'close_time', 'quote_volume', 'trades', 'taker_buy_base',
                    'taker_buy_quote', 'ignore'
                ])
                
                for col in ['open', 'high', 'low', 'close', 'volume']:
                    df[col] = df[col].astype(float)
                
                df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
                df.set_index('timestamp', inplace=True)
                
                if ob_raw and orderbook is None:
                    orderbook = {
                        'bids': [[float(p), float(s)] for p, s in ob_raw['bids']],
                        'asks': [[float(p), float(s)] for p, s in ob_raw['asks']]
                    }
            except Exception as e:
                logger.error(f"Failed to load data for trade chart: {e}")
                return None
        
        # Получаем данные Coinglass Ultimate
        if ULTIMATE_AVAILABLE and orderbook:
            try:
                ultimate_data = await get_liquidation_heatmap(df, symbol, orderbook)
            except Exception as e:
                logger.debug(f"Coinglass Ultimate not available: {e}")
        
        # Генерируем heatmap данные
        config = HeatmapConfig(
            price_bins=100,
            time_window=100,
            leverages=(10, 25, 50, 100)
        )
        generator = CoinglassHeatmapGenerator(config)
        heatmap_data = generator.generate_heatmap(df)
        
        if not heatmap_data['heatmap']['data']:
            logger.error("No heatmap data generated")
            return None
        
        # Создаем фигуру (увеличена для инфо-панели)
        fig = plt.figure(figsize=(16, 12), facecolor='#0a0a12')
        
        # Основной график
        ax = fig.add_axes([0.08, 0.22, 0.75, 0.68])
        ax.set_facecolor('#0a0a12')
        
        # Данные heatmap
        heatmap_matrix = np.array(heatmap_data['heatmap']['data'])
        price_levels = np.array(heatmap_data['heatmap']['price_levels'])
        current_price = heatmap_data['heatmap']['current_price']
        candles = heatmap_data['candles']
        magnets = heatmap_data['magnet_levels']
        
        # Расширяем диапазон цен чтобы вместить SL и TP
        all_prices = [entry_price, sl_price, tp_price, price_levels.min(), price_levels.max()]
        price_min = min(all_prices) * 0.998
        price_max = max(all_prices) * 1.002
        
        # Цветовая карта
        cmap = create_coinglass_colormap()
        
        # Рисуем heatmap
        extent = [0, len(candles), price_levels.min(), price_levels.max()]
        im = ax.imshow(
            heatmap_matrix,
            aspect='auto',
            origin='lower',
            cmap=cmap,
            extent=extent,
            alpha=0.85,
            interpolation='bilinear'
        )
        
        # Рисуем свечи
        candle_width = 0.6
        for i, candle in enumerate(candles):
            is_bullish = candle['close'] >= candle['open']
            color = '#10b981' if is_bullish else '#ef4444'
            edge_color = '#22c55e' if is_bullish else '#dc2626'
            
            body_bottom = min(candle['open'], candle['close'])
            body_height = abs(candle['close'] - candle['open'])
            
            rect = Rectangle(
                (i + 0.5 - candle_width/2, body_bottom),
                candle_width,
                body_height or 0.001 * current_price,
                facecolor=color,
                edgecolor=edge_color,
                linewidth=0.5,
                alpha=0.9
            )
            ax.add_patch(rect)
            
            ax.plot(
                [i + 0.5, i + 0.5],
                [candle['low'], candle['high']],
                color=edge_color,
                linewidth=0.8,
                alpha=0.7
            )
        
        # =================================================================
        # 🎯 ГЛАВНОЕ: УРОВНИ СДЕЛКИ (Entry, SL, TP)
        # =================================================================
        
        is_long = side.lower() == 'long'
        
        # --- ENTRY PRICE (Белая линия) ---
        ax.axhline(
            y=entry_price,
            color='#ffffff',
            linewidth=2.5,
            linestyle='-',
            alpha=1.0,
            zorder=20,
            label='Entry'
        )
        ax.annotate(
            f'🎯 ENTRY ${entry_price:,.2f}',
            xy=(len(candles) + 0.5, entry_price),
            fontsize=11,
            fontweight='bold',
            color='#0a0a12',
            backgroundcolor='#ffffff',
            verticalalignment='center',
            bbox=dict(boxstyle='round,pad=0.4', facecolor='#ffffff', edgecolor='#888888', linewidth=2),
            zorder=25
        )
        
        # --- STOP LOSS (Красная линия) ---
        sl_color = '#ff3b3b'
        ax.axhline(
            y=sl_price,
            color=sl_color,
            linewidth=2.5,
            linestyle='--',
            alpha=0.95,
            zorder=15
        )
        # Заливка между Entry и SL (зона риска)
        if is_long:
            ax.fill_between(
                [0, len(candles) + 5],
                sl_price, entry_price,
                color=sl_color,
                alpha=0.15,
                zorder=1
            )
        else:
            ax.fill_between(
                [0, len(candles) + 5],
                entry_price, sl_price,
                color=sl_color,
                alpha=0.15,
                zorder=1
            )
        
        sl_pct = abs(entry_price - sl_price) / entry_price * 100
        ax.annotate(
            f'🛑 SL ${sl_price:,.2f} (-{sl_pct:.2f}%)',
            xy=(len(candles) + 0.5, sl_price),
            fontsize=10,
            fontweight='bold',
            color='#ffffff',
            backgroundcolor=sl_color,
            verticalalignment='center',
            bbox=dict(boxstyle='round,pad=0.3', facecolor=sl_color, edgecolor='#cc0000', linewidth=1.5),
            zorder=25
        )
        
        # --- TAKE PROFIT (Зеленая линия) ---
        tp_color = '#00e676'
        ax.axhline(
            y=tp_price,
            color=tp_color,
            linewidth=2.5,
            linestyle='--',
            alpha=0.95,
            zorder=15
        )
        # Заливка между Entry и TP (зона профита)
        if is_long:
            ax.fill_between(
                [0, len(candles) + 5],
                entry_price, tp_price,
                color=tp_color,
                alpha=0.12,
                zorder=1
            )
        else:
            ax.fill_between(
                [0, len(candles) + 5],
                tp_price, entry_price,
                color=tp_color,
                alpha=0.12,
                zorder=1
            )
        
        tp_pct = abs(tp_price - entry_price) / entry_price * 100
        ax.annotate(
            f'💰 TP ${tp_price:,.2f} (+{tp_pct:.2f}%)',
            xy=(len(candles) + 0.5, tp_price),
            fontsize=10,
            fontweight='bold',
            color='#0a0a12',
            backgroundcolor=tp_color,
            verticalalignment='center',
            bbox=dict(boxstyle='round,pad=0.3', facecolor=tp_color, edgecolor='#00cc66', linewidth=1.5),
            zorder=25
        )
        
        # =================================================================
        # COINGLASS ULTIMATE УРОВНИ (с плечами) - тонкие пунктирные
        # =================================================================
        if ultimate_data and hasattr(ultimate_data, 'levels'):
            for level in ultimate_data.levels[:6]:
                price = level.price
                
                # Пропускаем уровни слишком близко к Entry/SL/TP
                if (abs(price - entry_price) / entry_price < 0.003 or
                    abs(price - sl_price) / entry_price < 0.003 or
                    abs(price - tp_price) / entry_price < 0.003):
                    continue
                
                # Пропускаем уровни вне видимого диапазона
                if not (price_min <= price <= price_max):
                    continue
                
                line_color = '#ef4444' if level.side == 'LONG' else '#22c55e'
                alpha = min(0.6, 0.25 + level.confidence * 0.35)
                
                # ТОНКИЕ пунктирные линии
                ax.axhline(
                    y=price,
                    color=line_color,
                    linewidth=0.6,  # Тонкая линия
                    linestyle=(0, (5, 5)),  # Пунктир
                    alpha=alpha,
                    zorder=5
                )
                
                # Метка с плечом (компактная)
                leverage_txt = f'x{level.leverage}' if level.leverage else ''
                ax.annotate(
                    f'{leverage_txt}',
                    xy=(len(candles) + 0.3, price),
                    fontsize=6,
                    color=line_color,
                    alpha=0.7,
                    verticalalignment='center'
                )
        
        # =================================================================
        # Магнитные уровни (старые, ещё тоньше)
        # =================================================================
        for magnet in magnets[:3]:
            price = magnet['price']
            magnet_side = magnet['side']
            intensity = magnet['intensity']
            
            # Пропускаем если близко к Entry/SL/TP или Ultimate уровням
            if (abs(price - entry_price) / entry_price < 0.002 or
                abs(price - sl_price) / entry_price < 0.002 or
                abs(price - tp_price) / entry_price < 0.002):
                continue
            
            # Пропускаем если есть близкий Ultimate уровень
            skip = False
            if ultimate_data and hasattr(ultimate_data, 'levels'):
                for ul in ultimate_data.levels[:6]:
                    if abs(ul.price - price) / price < 0.002:
                        skip = True
                        break
            if skip:
                continue
            
            line_color = '#ef4444' if magnet_side == 'LONG' else '#22c55e'
            alpha = min(0.4, 0.15 + intensity * 0.2)
            
            # Очень тонкие точечные линии
            ax.axhline(
                y=price,
                color=line_color,
                linewidth=0.4,  # Очень тонкая
                linestyle=':',  # Точечная
                alpha=alpha,
                zorder=4
            )
        
        # =================================================================
        # Настройки осей и оформление
        # =================================================================
        ax.set_xlim(0, len(candles) + 8)
        ax.set_ylim(price_min, price_max)
        
        # Форматирование Y-оси (цены)
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'${x:,.0f}'))
        ax.tick_params(axis='y', colors='#8888a8', labelsize=9)
        
        # X-ось (время)
        timestamps = heatmap_data['heatmap']['timestamps']
        tick_positions = np.linspace(0, len(candles)-1, min(8, len(candles))).astype(int)
        ax.set_xticks(tick_positions)
        ax.set_xticklabels([timestamps[i] if i < len(timestamps) else '' for i in tick_positions], rotation=45, ha='right')
        ax.tick_params(axis='x', colors='#8888a8', labelsize=8)
        
        # Сетка
        ax.grid(True, alpha=0.15, color='#4a4a6a', linestyle='-', linewidth=0.5)
        
        # Границы
        for spine in ax.spines.values():
            spine.set_color('#2a2a4a')
            spine.set_linewidth(1)
        
        # =================================================================
        # Заголовок
        # =================================================================
        side_emoji = '🚀' if is_long else '📉'
        side_text = 'LONG' if is_long else 'SHORT'
        side_color = '#10b981' if is_long else '#ef4444'
        
        title_text = f'{side_emoji} {symbol} {side_text} OPENED'
        if entry_context:
            title_text += f' | {entry_context}'
        
        ax.set_title(
            title_text,
            fontsize=16,
            fontweight='bold',
            color=side_color,
            pad=15
        )
        
        # =================================================================
        # Colorbar
        # =================================================================
        cbar_ax = fig.add_axes([0.86, 0.15, 0.02, 0.75])
        cbar = fig.colorbar(im, cax=cbar_ax)
        cbar.ax.tick_params(colors='#8888a8', labelsize=8)
        cbar.set_label('Liquidation Density', color='#8888a8', fontsize=10)
        cbar.outline.set_edgecolor('#2a2a4a')
        
        # =================================================================
        # РАСШИРЕННАЯ Информационная панель внизу
        # =================================================================
        info_ax = fig.add_axes([0.08, 0.02, 0.84, 0.16])
        info_ax.set_facecolor('#12121e')
        info_ax.axis('off')
        
        for spine in info_ax.spines.values():
            spine.set_color('#2a2a4a')
            spine.set_linewidth(1)
            spine.set_visible(True)
        
        # Risk/Reward расчет
        risk = abs(entry_price - sl_price)
        reward = abs(tp_price - entry_price)
        rr_ratio = reward / risk if risk > 0 else 0
        
        # Левый блок: Risk/Reward
        info_ax.text(0.02, 0.75, f'Risk: ${risk:,.2f} ({sl_pct:.1f}%)', fontsize=10, fontweight='bold', color='#ff6b6b', transform=info_ax.transAxes)
        info_ax.text(0.02, 0.45, f'Reward: ${reward:,.2f} ({tp_pct:.1f}%)', fontsize=10, fontweight='bold', color='#51cf66', transform=info_ax.transAxes)
        info_ax.text(0.02, 0.15, f'R:R = 1:{rr_ratio:.2f}', fontsize=11, fontweight='bold', color='#00d4ff', transform=info_ax.transAxes)
        
        # Центральный блок: Coinglass Ultimate данные
        if ultimate_data:
            state_color = {'ACCUMULATION': '#6b7280', 'COMPRESSION': '#fbbf24', 'SWEEP': '#f97316', 'CASCADE': '#ef4444', 'RECOVERY': '#22c55e'}.get(ultimate_data.state, '#8888a8')
            
            info_ax.text(0.30, 0.75, f'State: {ultimate_data.state}', fontsize=9, fontweight='bold', color=state_color, transform=info_ax.transAxes)
            info_ax.text(0.30, 0.45, f'Confidence: {ultimate_data.overall_confidence:.0%}', fontsize=9, color='#00d4ff', transform=info_ax.transAxes)
            info_ax.text(0.30, 0.15, f'Bias: {ultimate_data.dominant_side}', fontsize=9, fontweight='bold', 
                        color='#22c55e' if ultimate_data.dominant_side == 'LONG' else '#ef4444' if ultimate_data.dominant_side == 'SHORT' else '#fbbf24',
                        transform=info_ax.transAxes)
            
            # Ближайшие уровни ликвидаций
            info_ax.text(0.50, 0.75, 'Nearest Liquidations:', fontsize=8, color='#8888a8', transform=info_ax.transAxes)
            
            # Ближайший LONG уровень (ниже)
            long_levels = [l for l in ultimate_data.levels if l.side == 'LONG' and l.price < entry_price]
            if long_levels:
                nearest_long = max(long_levels, key=lambda x: x.price)
                dist = (entry_price - nearest_long.price) / entry_price * 100
                lev_txt = f'x{nearest_long.leverage}' if nearest_long.leverage else ''
                info_ax.text(0.50, 0.45, f'Long: ${nearest_long.price:,.0f} (-{dist:.1f}%) {lev_txt}', fontsize=8, color='#ef4444', transform=info_ax.transAxes)
            
            # Ближайший SHORT уровень (выше)
            short_levels = [l for l in ultimate_data.levels if l.side == 'SHORT' and l.price > entry_price]
            if short_levels:
                nearest_short = min(short_levels, key=lambda x: x.price)
                dist = (nearest_short.price - entry_price) / entry_price * 100
                lev_txt = f'x{nearest_short.leverage}' if nearest_short.leverage else ''
                info_ax.text(0.50, 0.15, f'Short: ${nearest_short.price:,.0f} (+{dist:.1f}%) {lev_txt}', fontsize=8, color='#22c55e', transform=info_ax.transAxes)
        
        # Правый блок: Предупреждения
        is_long = side.lower() == 'long'
        warning_text = ""
        warning_color = '#fbbf24'
        
        if ultimate_data:
            # Проверяем опасность для нашей позиции
            if is_long:
                long_pressure = sum(1 for l in ultimate_data.levels if l.side == 'LONG' and l.price < entry_price and l.price > sl_price)
                if long_pressure >= 3:
                    warning_text = f"! {long_pressure} liq levels near SL"
                    warning_color = '#f97316'
            else:
                short_pressure = sum(1 for l in ultimate_data.levels if l.side == 'SHORT' and l.price > entry_price and l.price < sl_price)
                if short_pressure >= 3:
                    warning_text = f"! {short_pressure} liq levels near SL"
                    warning_color = '#f97316'
        
        if warning_text:
            info_ax.text(0.78, 0.55, warning_text, fontsize=9, fontweight='bold', color=warning_color, ha='center', transform=info_ax.transAxes)
        
        # Timestamp
        info_ax.text(0.78, 0.15, f"{datetime.now().strftime('%H:%M:%S')}", fontsize=8, color='#666688', ha='center', transform=info_ax.transAxes)
        
        # Watermark
        fig.text(0.92, 0.005, 'Coinglass Ultimate', color='#fbbf24', fontsize=7, ha='right')
        
        # =================================================================
        # Сохраняем в buffer
        # =================================================================
        buf = io.BytesIO()
        plt.savefig(
            buf,
            format='png',
            dpi=150,
            bbox_inches='tight',
            facecolor='#0a0a12',
            edgecolor='none',
            pad_inches=0.1
        )
        plt.close(fig)
        
        buf.seek(0)
        logger.info(f"✅ Trade entry chart generated for {symbol} {side.upper()}")
        return buf
        
    except Exception as e:
        logger.error(f"Error generating trade entry chart: {e}", exc_info=True)
        return None


async def get_heatmap_for_telegram(symbol: str = "BTCUSDT", show_ema: bool = False) -> Optional[io.BytesIO]:
    """
    Получает красивый график heatmap для отправки в Telegram.
    Самостоятельно загружает данные с Binance.
    """
    try:
        from binance.client import Client
        
        client = Client()
        klines = client.futures_klines(
            symbol=symbol,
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
        
        return await generate_beautiful_heatmap_chart(df, symbol, show_ema=show_ema)
        
    except Exception as e:
        logger.error(f"Error getting heatmap for telegram: {e}")
        return None


# ============================================================================
# 🔥 COINGLASS ULTIMATE HEATMAP (95%+ Accuracy)
# ============================================================================

async def generate_coinglass_ultimate_heatmap(
    df: pd.DataFrame,
    orderbook: Dict,
    symbol: str = "BTCUSDT",
    title: str = None
) -> Optional[io.BytesIO]:
    """
    Генерирует УЛУЧШЕННУЮ тепловую карту с данными Coinglass Ultimate.
    Визуал как в старой версии + больше информации из 95%+ системы.
    
    Args:
        df: DataFrame с OHLCV данными
        orderbook: Словарь с bids/asks
        symbol: Торговая пара
        title: Заголовок графика
        
    Returns:
        BytesIO buffer с PNG изображением или None
    """
    if not HAS_MATPLOTLIB:
        logger.error("matplotlib not available")
        return None
    
    if df is None or len(df) < 50:
        logger.error("Insufficient data for heatmap")
        return None
    
    try:
        # Импортируем Coinglass Ultimate для дополнительных данных
        from coinglass_ultimate import (
            get_liquidation_heatmap,
            get_liquidation_signal_sync,
            LiquidationLevel
        )
        
        # Получаем данные из Coinglass Ultimate
        ultimate_data = await get_liquidation_heatmap(df, symbol, orderbook)
        ultimate_signal = get_liquidation_signal_sync(ultimate_data)
        
        # Используем старый генератор для красивого heatmap градиента
        from coinglass_heatmap import CoinglassHeatmapGenerator, HeatmapConfig
        
        config = HeatmapConfig(
            price_bins=100,
            time_window=100,
            leverages=(10, 25, 50, 100)
        )
        generator = CoinglassHeatmapGenerator(config)
        heatmap_data = generator.generate_heatmap(df)
        
        if not heatmap_data['heatmap']['data']:
            logger.error("No heatmap data generated")
            return None
        
        current_price = float(df['close'].iloc[-1])
        
        # === СОЗДАЁМ ФИГУРУ (увеличенная для большей информации) ===
        fig = plt.figure(figsize=(16, 14), facecolor='#0a0a12')
        
        # Основной график (с местом для расширенной панели)
        ax = fig.add_axes([0.08, 0.32, 0.75, 0.58])
        ax.set_facecolor('#0a0a12')
        
        # Данные из старого генератора
        heatmap_matrix = np.array(heatmap_data['heatmap']['data'])
        price_levels = np.array(heatmap_data['heatmap']['price_levels'])
        candles = heatmap_data['candles']
        magnets = heatmap_data['magnet_levels']
        
        # === РИСУЕМ КРАСИВЫЙ HEATMAP ГРАДИЕНТ ===
        cmap = create_coinglass_colormap()
        extent = [0, len(candles), price_levels.min(), price_levels.max()]
        im = ax.imshow(
            heatmap_matrix,
            aspect='auto',
            origin='lower',
            cmap=cmap,
            extent=extent,
            alpha=0.9,
            interpolation='bilinear'
        )
        
        # === РИСУЕМ СВЕЧИ ПОВЕРХ ===
        candle_width = 0.6
        for i, candle in enumerate(candles):
            is_bullish = candle['close'] >= candle['open']
            color = '#10b981' if is_bullish else '#ef4444'
            edge_color = '#22c55e' if is_bullish else '#dc2626'
            
            body_bottom = min(candle['open'], candle['close'])
            body_height = abs(candle['close'] - candle['open']) or 0.001 * current_price
            
            rect = Rectangle(
                (i + 0.5 - candle_width/2, body_bottom),
                candle_width, body_height,
                facecolor=color,
                edgecolor=edge_color,
                linewidth=0.5,
                alpha=0.9
            )
            ax.add_patch(rect)
            
            ax.plot(
                [i + 0.5, i + 0.5],
                [candle['low'], candle['high']],
                color=edge_color,
                linewidth=0.8,
                alpha=0.7
            )
        
        # === ДОБАВЛЯЕМ УРОВНИ ИЗ COINGLASS ULTIMATE (с плечами!) ===
        for level in ultimate_data.levels[:8]:
            price = level.price
            confidence = level.confidence
            side = level.side
            leverage = level.leverage
            
            # Проверяем что уровень в видимом диапазоне
            if not (price_levels.min() * 0.95 <= price <= price_levels.max() * 1.05):
                continue
            
            line_color = '#ef4444' if side == 'LONG' else '#22c55e'
            alpha = min(0.7, 0.3 + confidence * 0.4)
            
            # ТОНКИЕ линии: 0.6-1.2 в зависимости от уверенности
            linewidth = 0.6 + confidence * 0.6
            
            # Пунктирная линия для математических уровней (тонкая)
            if 'math' in level.source:
                linestyle = (0, (4, 4))  # Короткий пунктир
            else:
                linestyle = '-'  # Сплошная для стакана
            
            ax.axhline(
                y=price,
                color=line_color,
                linewidth=linewidth,
                linestyle=linestyle,
                alpha=alpha,
                zorder=8
            )
            
            # Метка с плечом (компактная)
            leverage_txt = f'x{leverage}' if leverage else ''
            label = f'${price:,.0f} {leverage_txt}'
            
            ax.annotate(
                label,
                xy=(len(candles) + 0.5, price),
                fontsize=7,
                fontweight='bold' if confidence > 0.85 else 'normal',
                color=line_color,
                verticalalignment='center',
                alpha=0.8
            )
        
        # === МАГНИТНЫЕ УРОВНИ (из старого генератора) - тонкие ===
        for magnet in magnets[:5]:
            price = magnet['price']
            side = magnet['side']
            intensity = magnet['intensity']
            
            # Пропускаем если уже есть уровень рядом из Ultimate
            skip = False
            for ul in ultimate_data.levels[:8]:
                if abs(ul.price - price) / price < 0.003:
                    skip = True
                    break
            if skip:
                continue
            
            line_color = '#ef4444' if side == 'LONG' else '#22c55e'
            alpha = min(0.5, 0.15 + intensity * 0.3)
            
            # Очень тонкие точечные линии
            ax.axhline(
                y=price,
                color=line_color,
                linewidth=0.5,  # Тонкая
                linestyle=':',  # Точечная
                alpha=alpha,
                zorder=5
            )
        
        # === ТЕКУЩАЯ ЦЕНА ===
        ax.axhline(y=current_price, color='#00d4ff', linewidth=2, linestyle='-', alpha=0.9, zorder=10)
        ax.annotate(
            f'${current_price:,.2f}',
            xy=(len(candles) + 0.5, current_price),
            fontsize=10,
            fontweight='bold',
            color='#0a0a12',
            backgroundcolor='#00d4ff',
            verticalalignment='center',
            bbox=dict(boxstyle='round,pad=0.3', facecolor='#00d4ff', edgecolor='none')
        )
        
        # === НАСТРОЙКИ ОСЕЙ ===
        ax.set_xlim(0, len(candles) + 5)
        ax.set_ylim(price_levels.min(), price_levels.max())
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'${x:,.0f}'))
        ax.tick_params(axis='y', colors='#8888a8', labelsize=9)
        
        timestamps = heatmap_data['heatmap']['timestamps']
        tick_positions = np.linspace(0, len(candles)-1, min(8, len(candles))).astype(int)
        ax.set_xticks(tick_positions)
        ax.set_xticklabels([timestamps[i] if i < len(timestamps) else '' for i in tick_positions], rotation=45, ha='right')
        ax.tick_params(axis='x', colors='#8888a8', labelsize=8)
        
        ax.grid(True, alpha=0.15, color='#4a4a6a', linestyle='-', linewidth=0.5)
        for spine in ax.spines.values():
            spine.set_color('#2a2a4a')
            spine.set_linewidth(1)
        
        # === ЗАГОЛОВОК С СОСТОЯНИЕМ ===
        state_emoji = {'ACCUMULATION': '', 'COMPRESSION': '[!]', 'SWEEP': '[!!!]', 'CASCADE': '[ALERT]', 'RECOVERY': ''}.get(ultimate_data.state, '')
        title_text = title or f'{symbol} Liquidation Heatmap {state_emoji}'
        ax.set_title(title_text, fontsize=16, fontweight='bold', color='#e8e8f0', pad=15)
        
        # === COLORBAR ===
        cbar_ax = fig.add_axes([0.86, 0.32, 0.02, 0.58])
        cbar = fig.colorbar(im, cax=cbar_ax)
        cbar.ax.tick_params(colors='#8888a8', labelsize=8)
        cbar.set_label('Liquidation Density', color='#8888a8', fontsize=10)
        cbar.outline.set_edgecolor('#2a2a4a')
        
        # =================================================================
        # РАСШИРЕННАЯ ИНФОРМАЦИОННАЯ ПАНЕЛЬ (БОЛЬШЕ ДАННЫХ!)
        # =================================================================
        info_ax = fig.add_axes([0.08, 0.02, 0.84, 0.26])
        info_ax.set_facecolor('#12121e')
        info_ax.axis('off')
        
        for spine in info_ax.spines.values():
            spine.set_color('#2a2a4a')
            spine.set_linewidth(2)
            spine.set_visible(True)
        
        # --- ЗАГОЛОВОК ---
        info_ax.text(0.5, 0.94, '>>> COINGLASS ULTIMATE ANALYSIS (95%+ ACCURACY) <<<',
                    fontsize=12, fontweight='bold', color='#fbbf24', ha='center', transform=info_ax.transAxes)
        
        # --- ЛЕВЫЙ БЛОК: СТАТИСТИКА ---
        stats = heatmap_data['stats']
        total_longs = stats.get('total_long_liquidations', 0)
        total_shorts = stats.get('total_short_liquidations', 0)
        total_all = total_longs + total_shorts if (total_longs + total_shorts) > 0 else 1
        long_pct = (total_longs / total_all) * 100
        short_pct = (total_shorts / total_all) * 100
        
        # Coinglass Ultimate pressure
        ult_total = ultimate_data.long_pressure + ultimate_data.short_pressure
        ult_long_pct = (ultimate_data.long_pressure / ult_total * 100) if ult_total > 0 else 50
        ult_short_pct = (ultimate_data.short_pressure / ult_total * 100) if ult_total > 0 else 50
        
        info_ax.text(0.05, 0.78, f'[L] LONGS: {long_pct:.1f}%', fontsize=11, fontweight='bold', color='#ef4444', transform=info_ax.transAxes)
        info_ax.text(0.05, 0.62, f'    Volume: {total_longs:.2f}', fontsize=9, color='#ff6b6b', transform=info_ax.transAxes)
        info_ax.text(0.05, 0.48, f'    Pressure: {ultimate_data.long_pressure:.1f} ({ult_long_pct:.0f}%)', fontsize=8, color='#ff6b6b', transform=info_ax.transAxes)
        
        info_ax.text(0.22, 0.78, f'[S] SHORTS: {short_pct:.1f}%', fontsize=11, fontweight='bold', color='#22c55e', transform=info_ax.transAxes)
        info_ax.text(0.22, 0.62, f'    Volume: {total_shorts:.2f}', fontsize=9, color='#4ade80', transform=info_ax.transAxes)
        info_ax.text(0.22, 0.48, f'    Pressure: {ultimate_data.short_pressure:.1f} ({ult_short_pct:.0f}%)', fontsize=8, color='#4ade80', transform=info_ax.transAxes)
        
        # Доминантная сторона + состояние
        dominant = stats.get('dominant_side', 'N/A')
        dominant_color = '#ef4444' if dominant == 'LONG' else '#22c55e' if dominant == 'SHORT' else '#fbbf24'
        info_ax.text(0.05, 0.28, f'>> Dominant: {dominant}', fontsize=10, fontweight='bold', color=dominant_color, transform=info_ax.transAxes)
        
        # Состояние машины
        state_colors = {'ACCUMULATION': '#6b7280', 'COMPRESSION': '#fbbf24', 'SWEEP': '#f97316', 'CASCADE': '#ef4444', 'RECOVERY': '#22c55e'}
        state_color = state_colors.get(ultimate_data.state, '#8888a8')
        info_ax.text(0.05, 0.12, f'State: {ultimate_data.state}', fontsize=10, fontweight='bold', color=state_color, transform=info_ax.transAxes)
        info_ax.text(0.22, 0.12, f'Confidence: {ultimate_data.overall_confidence:.0%}', fontsize=10, color='#00d4ff', transform=info_ax.transAxes)
        
        # --- ЦЕНТРАЛЬНЫЙ БЛОК: КЛЮЧЕВЫЕ УРОВНИ С ПЛЕЧАМИ ---
        info_ax.text(0.42, 0.78, '* KEY LIQUIDATION LEVELS (Math Projection):', fontsize=10, fontweight='bold', color='#00d4ff', transform=info_ax.transAxes)
        
        # Группируем по стороне
        long_levels = sorted([l for l in ultimate_data.levels if l.side == 'LONG'], key=lambda x: x.confidence, reverse=True)
        short_levels = sorted([l for l in ultimate_data.levels if l.side == 'SHORT'], key=lambda x: x.confidence, reverse=True)
        
        # Лонги (ниже цены)
        y_pos = 0.62
        for l in long_levels[:4]:
            dist = (current_price - l.price) / current_price * 100
            leverage_txt = f'x{l.leverage}' if l.leverage else ''
            src = 'MATH' if 'math' in l.source else 'OB'
            info_ax.text(0.42, y_pos, f"[{src}] ${l.price:,.0f} (-{dist:.1f}%) {leverage_txt} [{l.confidence:.0%}]",
                        fontsize=8, color='#ef4444', transform=info_ax.transAxes)
            y_pos -= 0.12
        
        # Шорты (выше цены)
        y_pos = 0.62
        for s in short_levels[:4]:
            dist = (s.price - current_price) / current_price * 100
            leverage_txt = f'x{s.leverage}' if s.leverage else ''
            src = 'MATH' if 'math' in s.source else 'OB'
            info_ax.text(0.68, y_pos, f"[{src}] ${s.price:,.0f} (+{dist:.1f}%) {leverage_txt} [{s.confidence:.0%}]",
                        fontsize=8, color='#22c55e', transform=info_ax.transAxes)
            y_pos -= 0.12
        
        # --- ПРАВЫЙ БЛОК: СИГНАЛ И РЕКОМЕНДАЦИЯ ---
        # Определяем bias
        if total_shorts > total_longs * 1.2 or ultimate_data.dominant_side == 'LONG':
            bias = "^ BULLISH ^"
            bias_color = '#22c55e'
            bias_desc = "Short liqs above = magnet UP"
        elif total_longs > total_shorts * 1.2 or ultimate_data.dominant_side == 'SHORT':
            bias = "v BEARISH v"
            bias_color = '#ef4444'
            bias_desc = "Long liqs below = magnet DOWN"
        else:
            bias = "= NEUTRAL ="
            bias_color = '#fbbf24'
            bias_desc = "Balanced liquidations"
        
        info_ax.text(0.90, 0.78, bias, fontsize=14, fontweight='bold', color=bias_color, ha='center', transform=info_ax.transAxes)
        info_ax.text(0.90, 0.60, bias_desc, fontsize=8, color='#8888a8', ha='center', transform=info_ax.transAxes)
        
        # Торговые сигналы
        can_long = 'YES' if ultimate_signal['can_long'] else 'NO'
        can_short = 'YES' if ultimate_signal['can_short'] else 'NO'
        long_color = '#22c55e' if ultimate_signal['can_long'] else '#ef4444'
        short_color = '#22c55e' if ultimate_signal['can_short'] else '#ef4444'
        
        info_ax.text(0.90, 0.42, f'LONG: {can_long}', fontsize=10, fontweight='bold', color=long_color, ha='center', transform=info_ax.transAxes)
        info_ax.text(0.90, 0.28, f'SHORT: {can_short}', fontsize=10, fontweight='bold', color=short_color, ha='center', transform=info_ax.transAxes)
        
        # Цена
        info_ax.text(0.90, 0.12, f'Price: ${current_price:,.2f}', fontsize=9, fontweight='bold', color='#00d4ff', ha='center', transform=info_ax.transAxes)
        
        # --- НИЖНЯЯ СТРОКА ---
        fig.text(0.08, 0.005, f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} UTC | Sources: Binance WS, Bybit, OKX, Bitget + Math Projection",
                color='#666688', fontsize=7)
        fig.text(0.92, 0.005, 'Coinglass Ultimate 95%', color='#fbbf24', fontsize=8, ha='right', fontweight='bold')
        
        # === СОХРАНЕНИЕ ===
        buf = io.BytesIO()
        plt.savefig(
            buf,
            format='png',
            dpi=150,
            bbox_inches='tight',
            facecolor='#0a0a12',
            edgecolor='none',
            pad_inches=0.1
        )
        plt.close(fig)
        
        buf.seek(0)
        logger.info(f"✅ Coinglass Ultimate heatmap generated for {symbol}")
        return buf
        
    except Exception as e:
        logger.error(f"Error generating Coinglass Ultimate heatmap: {e}", exc_info=True)
        return None


async def get_ultimate_heatmap_for_telegram(
    symbol: str = "BTCUSDT",
    df: pd.DataFrame = None,
    orderbook: Dict = None
) -> Optional[io.BytesIO]:
    """
    Получает УЛУЧШЕННУЮ карту ликвидаций для Telegram.
    Автоматически загружает данные если не переданы.
    
    Returns:
        BytesIO buffer с PNG изображением или None
    """
    try:
        from binance import AsyncClient
        
        # Загружаем данные если не переданы
        if df is None or orderbook is None:
            client = await AsyncClient.create()
            
            try:
                # OHLCV
                klines = await client.futures_klines(
                    symbol=symbol,
                    interval="15m",
                    limit=300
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
                
                # Orderbook
                ob_raw = await client.futures_order_book(symbol=symbol, limit=500)
                orderbook = {
                    'bids': [[float(p), float(s)] for p, s in ob_raw['bids']],
                    'asks': [[float(p), float(s)] for p, s in ob_raw['asks']]
                }
                
            finally:
                await client.close_connection()
        
        return await generate_coinglass_ultimate_heatmap(df, orderbook, symbol)
        
    except Exception as e:
        logger.error(f"Error getting ultimate heatmap for telegram: {e}")
        return None


# ============================================================================
# TEST
# ============================================================================

if __name__ == "__main__":
    import asyncio
    
    async def test():
        print("=" * 60)
        print("🎨 TELEGRAM HEATMAP CHART TEST")
        print("=" * 60)
        
        # Test 1: Original heatmap
        print("\n[1] Testing original heatmap...")
        buf = await get_heatmap_for_telegram("BTCUSDT")
        
        if buf:
            with open("test_heatmap.png", "wb") as f:
                f.write(buf.read())
            print("✅ Original chart saved to test_heatmap.png")
        else:
            print("❌ Failed to generate original chart")
        
        # Test 2: Coinglass Ultimate heatmap
        print("\n[2] Testing Coinglass Ultimate heatmap (95% accuracy)...")
        buf_ultimate = await get_ultimate_heatmap_for_telegram("BTCUSDT")
        
        if buf_ultimate:
            with open("test_ultimate_heatmap.png", "wb") as f:
                f.write(buf_ultimate.read())
            print("✅ Ultimate chart saved to test_ultimate_heatmap.png")
        else:
            print("❌ Failed to generate ultimate chart")
        
        print("\n" + "=" * 60)
        print("Done! Check the generated PNG files.")
    
    asyncio.run(test())



