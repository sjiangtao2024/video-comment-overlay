# -*- coding: utf-8 -*- 

"""
模块2: 评论图片生成器
使用 Playwright 加载本地 HTML 模板，注入评论数据，并截图生成 PNG 图片。
"""

import json
from pathlib import Path
from playwright.sync_api import sync_playwright


def generate_comment_images(
    json_path: str, 
    output_path: str, 
    template_dir: str = "templates", 
    style: str = "default", 
    platform: str = "youtube", 
    font_scale: float = 1.0,
    progress_callback=None
):
    """
    使用Playwright和本地HTML模板生成评论图片。

    新流程:
    1. Python 端加载评论数据。
    2. Python 端循环处理评论，反复调用JS函数 getChunkHeight() 来测量高度，并以此为依据在Python端完成分块。
    3. Python 端循环最终分好的块，调用JS函数 renderChunk() 在页面上渲染，然后截图。
    """
    PLATFORM_PRESETS = {
        'xiaohongshu': {'width': 1080, 'height': 1440},
        'bilibili_short': {'width': 1080, 'height': 1920},
        'bilibili_video': {'width': 1920, 'height': 1080},
        'youtube': {'width': 1920, 'height': 1080},
    }
    preset = PLATFORM_PRESETS.get(platform, PLATFORM_PRESETS['youtube'])
    width, height = preset['width'], preset['height']

    print(f"\n--- 开始生成评论图片 ---")
    print(f"目标平台: {platform} (分辨率: {width}x{height})")
    print(f"字体缩放: {font_scale}")
    
    json_file = Path(json_path)
    output_dir = Path(output_path)
    template_path = (Path(template_dir) / "render.html").resolve()

    if not json_file.exists(): raise FileNotFoundError(f"JSON文件不存在: {json_path}")
    if not template_path.exists(): raise FileNotFoundError(f"模板文件不存在: {template_path}")

    output_dir.mkdir(parents=True, exist_ok=True)
    
    with open(json_file, 'r', encoding='utf-8') as f:
        comments_data = json.load(f)
    
    if not comments_data:
        print("评论文件为空，跳过图片生成。")
        return

    print("正在启动浏览器并进行智能分块...")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(device_scale_factor=2)
        try:
            page.goto(template_path.as_uri(), wait_until='domcontentloaded')
            page.set_viewport_size({"width": width, "height": height})
            page.wait_for_function("typeof window.getChunkHeight === 'function'")

            # --- 在 Python 端进行智能分块 ---
            final_chunks = []
            current_chunk = []
            print("正在测量评论以进行分块...")
            for i, comment in enumerate(comments_data):
                test_chunk = current_chunk + [comment]
                
                # 调用JS来测量这个测试块的高度
                js_code = f"window.getChunkHeight({json.dumps(test_chunk)}, {width}, {font_scale})"
                measured_height = page.evaluate(js_code)

                print(f"  [调试] 评论 {i+1}: 测试高度 {measured_height:.2f}px / {height}px")

                if measured_height > height and len(current_chunk) > 0:
                    final_chunks.append(current_chunk)
                    current_chunk = [comment]
                else:
                    current_chunk = test_chunk
            
            if current_chunk:
                final_chunks.append(current_chunk)
            
            num_chunks = len(final_chunks)
            print(f"分块完成，总共将生成 {num_chunks} 张图片。")

            # --- 循环渲染并截图 ---
            for i, chunk in enumerate(final_chunks):
                if progress_callback:
                    progress_callback({'status': 'generating_image', 'current': i + 1, 'total': num_chunks})
                
                print(f"正在渲染第 {i+1}/{num_chunks} 张图片...")
                page.evaluate(f"window.renderChunk({json.dumps(chunk)}, {width}, {font_scale})")
                
                image_path = output_dir / f"comment_{i+1:02d}.png"
                page.screenshot(path=str(image_path), full_page=False)
                print(f"已保存图片: {image_path.name}")

            print(f"\n成功生成并保存 {num_chunks} 张图片到: {output_dir.resolve()}")

        finally:
            browser.close()
            print("浏览器已关闭。")
