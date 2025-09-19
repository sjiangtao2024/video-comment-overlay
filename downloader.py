# -*- coding: utf-8 -*-

"""
模块1: 评论下载与过滤
封装 yt-dlp 调用逻辑，仅负责下载和过滤评论，不再处理视频文件。
此版本使用 yt-dlp.exe 命令行工具。
"""

import json
import os
import re
import sys
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Tuple, Optional, List, Dict, Any

# 从配置文件导入关键词列表
try:
    from config import SPAM_KEYWORDS, SENSITIVE_KEYWORDS
    print(f"[调试] 成功加载 {len(SPAM_KEYWORDS)} 个垃圾评论关键词和 {len(SENSITIVE_KEYWORDS)} 个敏感词。")
except ImportError as e:
    print(f"[调试] 警告：无法从 config.py 加载关键词列表: {e}", file=sys.stderr)
    # 如果无法导入配置文件，使用空列表作为默认值
    SPAM_KEYWORDS = []
    SENSITIVE_KEYWORDS = []


# --- 过滤与审查函数 (保持不变) ---

def contains_keyword(text: Optional[str], keywords: List[str]) -> bool:
    """通用关键词检测函数"""
    if not text:
        return False
    lower_text = text.lower()
    for keyword in keywords:
        if keyword.lower() in lower_text:
            return True
    return False

def censor_keywords(input_string: Optional[str], keywords: List[str]) -> Optional[str]:
    """将输入字符串中的指定关键词替换为'*'"""
    if not input_string:
        return input_string
    sorted_keywords = sorted(keywords, key=len, reverse=True)
    for keyword in sorted_keywords:
        pattern = re.compile(re.escape(keyword), re.IGNORECASE)
        input_string = pattern.sub('*' * len(keyword), input_string)
    return input_string

def is_spam_comment(text: Optional[str], author: Optional[str]) -> bool:
    """检查评论是否为广告或垃圾信息"""
    if contains_keyword(text, SPAM_KEYWORDS) or contains_keyword(author, SPAM_KEYWORDS):
        return True
    if text:
        url_pattern = re.compile(
            r'https?://[^\s/$.?#].[^\s]*|'
            r'www\.[-a-zA-Z0-9@:%._\+~#=]{2,256}\.[a-z]{2,6}\b|'
            r'\b[a-zA-Z0-9-]+\.(com|net|org|shop|xyz|cn|top|dev|app)\b'
        )
        if url_pattern.search(text):
            return True
    return False

def is_sensitive_comment(text: Optional[str]) -> bool:
    """
    检查评论是否包含敏感内容。
    - 检查 SENSITIVE_KEYWORDS 列表中的关键词。
    - 检查是否单独使用“大陆”/“大陸”（允许“中国大陆”/“中國大陸”）。
    - 检查是否同时出现“台湾”/“台灣”和“中国”/“中國”。
    """
    if not text:
        return False

    # 规则 1: 检查 SENSITIVE_KEYWORDS 列表中的关键词
    if contains_keyword(text, SENSITIVE_KEYWORDS):
        print(f"[调试] 触发敏感词过滤 (来自列表): {text[:100]}") # 打印部分内容以防过长
        return True

    # 规则 2: 检查是否单独使用“大陆”或“大陸”
    has_dalu = '大陆' in text or '大陸' in text
    has_zhongguo_dalu = '中国大陆' in text or '中國大陸' in text
    if has_dalu and not has_zhongguo_dalu:
        print(f"[调试] 触发敏感词过滤 (单独使用'大陆'/'大陸'): {text[:100]}")
        return True

    # 规则 3: 检查是否同时出现“台湾”/“台灣”和“中国”/“中國”
    has_taiwan = '台湾' in text or '台灣' in text
    has_zhongguo = '中国' in text or '中國' in text
    if has_taiwan and has_zhongguo:
        print(f"[调试] 触发敏感词过滤 (台湾/台灣 和 中国/中國 并存): {text[:100]}")
        return True

    return False

def process_comment(comment: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """处理单个评论，返回处理后的字典和处理状态"""
    comment_text = comment.get('text')
    author_name = comment.get('author', '')
    if author_name.startswith('@'):
        author_name = author_name[1:]

    if is_spam_comment(comment_text, author_name):
        return None, 'spam'
    if is_sensitive_comment(comment_text):
        return None, 'sensitive'

    original_author = author_name
    censored_author = censor_keywords(author_name, SENSITIVE_KEYWORDS)
    was_censored = original_author != censored_author

    timestamp = comment.get('timestamp')
    readable_datetime = None
    if isinstance(timestamp, (int, float)):
        readable_datetime = datetime.fromtimestamp(timestamp).strftime('%Y-%m-%d %H:%M:%S')

    comment_data = {
        'username': censored_author,
        'text': comment_text,
        'likes': comment.get('like_count'),
        'datetime': readable_datetime,
        'replies': [],
        '_id': comment.get('id'),
        '_parent': comment.get('parent'),
    }
    return comment_data, 'censored_author' if was_censored else 'clean'


def _filter_and_structure_comments(info_data: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """直接处理yt-dlp返回的info字典，过滤并结构化评论"""
    threaded_comments = []
    stats = {'spam': 0, 'sensitive': 0, 'censored_author': 0, 'clean': 0}
    
    if info_data.get('comments'):
        comments_map = {}

        for comment in info_data['comments']:
            processed_comment, status = process_comment(comment)
            if processed_comment:
                comments_map[processed_comment['_id']] = processed_comment
            stats[status] += 1

        print("\n--- 评论过滤统计 ---")
        print(f"原始评论总数: {len(info_data['comments'])}")
        print(f"已过滤广告评论: {stats['spam']}")
        print(f"已过滤敏感评论: {stats['sensitive']}")
        print(f"已审查作者名: {stats['censored_author']}")
        print(f"有效评论数: {len(comments_map)}")
        print("--------------------")

        for comment_id, comment_obj in comments_map.items():
            parent_id = comment_obj.get('_parent')
            del comment_obj['_id']
            del comment_obj['_parent']

            if parent_id and parent_id != 'root':
                parent_comment = comments_map.get(parent_id)
                if parent_comment:
                    parent_comment['replies'].append(comment_obj)
            else:
                threaded_comments.append(comment_obj)
    
    threaded_comments.sort(key=lambda c: c.get('likes', 0) or 0, reverse=True)
    
    return threaded_comments, stats


# --- 主函数 (使用 subprocess) ---

def download_and_filter_comments(video_url: str, output_path: str, progress_callback=None) -> str:
    """
    仅下载并过滤评论，返回过滤后的 JSON 文件路径。
    使用 yt-dlp.exe 命令行工具。
    """
    output_dir = Path(output_path)
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"准备处理 URL (使用 yt-dlp.exe): {video_url}")
    if progress_callback:
        progress_callback({'status': 'starting_download'})

    # 构建 yt-dlp.exe 命令
    command = [
        "yt-dlp",
        "--get-comments",
        "--skip-download",
        "--ignore-errors",
        "-j",  # --print-json: 将信息以JSON格式打印到stdout
        video_url,
        "--extractor-arg", "youtube:comment_sort=recent",
        "--extractor-arg", "youtube:max_comments=100,all,all",
        "--socket-timeout", "30",
        "--retries", "3",
        "--fragment-retries", "3",
    ]

    try:
        print(f"正在执行命令: {' '.join(command)}")
        if progress_callback:
            progress_callback({'status': 'downloading_comments'})

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding='utf-8',
            check=False 
        )

        if result.returncode != 0:
            print("错误: yt-dlp.exe 执行失败。", file=sys.stderr)
            print(f"返回码: {result.returncode}", file=sys.stderr)
            print(f"Stderr:\n{result.stderr}", file=sys.stderr)
            raise Exception(f"yt-dlp.exe failed with return code {result.returncode}")

        if not result.stdout.strip():
             print("错误: yt-dlp.exe 没有返回任何输出。可能是因为视频没有评论或提取失败。", file=sys.stderr)
             print(f"Stderr:\n{result.stderr}", file=sys.stderr)
             raise Exception("yt-dlp.exe returned empty output.")

        info = json.loads(result.stdout)

        if progress_callback:
            progress_callback({'status': 'download_complete'})

        print("yt-dlp.exe 执行完成")
        downloaded_count = len(info.get('comments', [])) if info else 0
        print(f"下载到的评论数量: {downloaded_count}")

        if downloaded_count == 0:
            print("警告: 未下载到任何评论。")

        threaded_comments, stats = _filter_and_structure_comments(info)
        
        video_id = info.get('id', 'unknown_video')
        filtered_json_path = output_dir / f"{video_id}_filtered.json"
        with open(filtered_json_path, 'w', encoding='utf-8') as f:
            json.dump(threaded_comments, f, ensure_ascii=False, indent=2)
        
        print(f"过滤后的评论已保存至: {filtered_json_path}")

        return str(filtered_json_path)

    except FileNotFoundError:
        print("错误: 未找到 'yt-dlp' 命令。请确保 yt-dlp.exe 在系统的 PATH 路径中。", file=sys.stderr)
        raise
    except json.JSONDecodeError:
        print("错误: 解析 yt-dlp 输出的 JSON 时失败。", file=sys.stderr)
        print(f"收到的内容 (前500字符):\n{result.stdout[:500]}", file=sys.stderr)
        raise
    except Exception as e:
        print(f"执行yt-dlp时出错: {e}", file=sys.stderr)
        raise
