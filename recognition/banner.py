"""
横幅违规识别模块
使用YOLOv12检测横幅区域，PaddleOCR提取文字内容
与违规词库模糊匹配，匹配成功后向warning_banner队列投递告警
"""

import re
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from difflib import SequenceMatcher

import numpy as np
from loguru import logger

from recognition.model_loader import get_model_loader
from config.model_config import DETECTION_CONFIDENCE
from config.mq_config import AlarmQueue
from mq.producer import get_producer
from mq.utils import generate_message_id


# 违规词库（默认列表，可从数据库加载）
DEFAULT_BANNER_KEYWORDS = [
    "赌博", "色情", "诈骗", "暴力", "恐怖",
    "反动", "邪教", "非法", "假药", "虚假广告",
    "作弊", "替考", "枪支", "毒品", "走私",
]


class BannerRecognizer:
    """
    横幅违规识别器
    集成YOLOv12目标检测和PaddleOCR文字识别
    支持违规词库匹配和告警推送
    """

    def __init__(
        self,
        keywords: Optional[List[str]] = None,
        similarity_threshold: float = 0.8,
        conf_threshold: float = DETECTION_CONFIDENCE,
    ):
        """
        初始化横幅识别器

        Args:
            keywords: 违规关键词列表（默认使用内置词库）
            similarity_threshold: 模糊匹配相似度阈值
            conf_threshold: YOLOv12检测置信度阈值
        """
        # 加载关键词
        self._keywords = keywords or DEFAULT_BANNER_KEYWORDS
        self._similarity_threshold = similarity_threshold
        self._conf_threshold = conf_threshold

        # 获取模型加载器
        self._model_loader = get_model_loader()

        # 状态追踪
        self._last_alarm_time: Dict[str, float] = {}  # source_id -> 上次告警时间
        self._alarm_cooldown = 60  # 同一视频源告警冷却时间（秒）

        logger.info(
            f"[BannerRecognizer] 初始化完成，关键词数: {len(self._keywords)}"
        )

    def load_keywords_from_db(self, session) -> bool:
        """
        从数据库加载违规关键词

        Args:
            session: 数据库会话

        Returns:
            bool: 加载是否成功
        """
        try:
            from db.models.keyword import Keyword

            # 查询横幅类型关键词
            db_keywords = session.query(Keyword).filter(
                Keyword.keyword_type == "banner"
            ).all()

            if db_keywords:
                self._keywords = [k.keyword for k in db_keywords]
                logger.info(
                    f"[BannerRecognizer] 从数据库加载关键词: {len(self._keywords)}个"
                )
                return True
            else:
                logger.warning("[BannerRecognizer] 数据库中无横幅关键词，使用默认词库")
                return False

        except Exception as e:
            logger.error(f"[BannerRecognizer] 加载关键词失败: {e}")
            return False

    def _match_keyword(self, text: str) -> Tuple[Optional[str], float]:
        """
        模糊匹配文字内容与违规词库

        Args:
            text: 待匹配的文字内容

        Returns:
            Tuple[Optional[str], float]: 匹配的关键词和相似度
        """
        if not text or not self._keywords:
            return None, 0.0

        # 清理文字
        clean_text = re.sub(r'\s+', '', text)

        # 精确匹配
        for keyword in self._keywords:
            if keyword in clean_text:
                return keyword, 1.0

        # 模糊匹配
        for keyword in self._keywords:
            similarity = SequenceMatcher(
                None, keyword, clean_text
            ).ratio()

            if similarity >= self._similarity_threshold:
                return keyword, similarity

        return None, 0.0

    async def recognize(
        self,
        image: np.ndarray,
        source_id: str,
    ) -> Optional[Dict[str, Any]]:
        """
        执行横幅违规识别

        Args:
            image: 输入图像
            source_id: 视频源ID

        Returns:
            Optional[Dict[str, Any]]: 识别结果，失败返回None
        """
        start_time = time.time()

        # 检查告警冷却时间
        current_time = time.time()
        last_alarm = self._last_alarm_time.get(source_id, 0)
        if current_time - last_alarm < self._alarm_cooldown:
            logger.debug(
                f"[BannerRecognizer] 告警冷却中: source_id={source_id}"
            )
            return None

        try:
            # 步骤1：YOLOv12检测横幅区域
            banner_detections = self._model_loader.detect_banner(image)

            if banner_detections is None or len(banner_detections) == 0:
                logger.debug(
                    f"[BannerRecognizer] 未检测到横幅区域: source_id={source_id}"
                )
                return None

            # 步骤2：遍历检测到的横幅区域，进行OCR识别
            violations = []

            for detection in banner_detections:
                x1, y1, x2, y2, score, class_id = detection

                # 过滤低置信度检测
                if score < self._conf_threshold:
                    continue

                # 裁剪横幅区域
                h, w = image.shape[:2]
                x1, y1 = int(max(0, x1)), int(max(0, y1))
                x2, y2 = int(min(w, x2)), int(min(h, y2))

                if x2 <= x1 or y2 <= y1:
                    continue

                roi_image = image[y1:y2, x1:x2]

                # 步骤3：PaddleOCR识别文字
                ocr_results = self._model_loader.recognize_text(roi_image)

                if not ocr_results:
                    continue

                # 拼接识别文字
                full_text = " ".join([r["text"] for r in ocr_results])

                # 步骤4：违规词匹配
                matched_keyword, similarity = self._match_keyword(full_text)

                if matched_keyword:
                    violations.append({
                        "bbox": [float(x1), float(y1), float(x2), float(y2)],
                        "confidence": float(score),
                        "text": full_text,
                        "matched_keyword": matched_keyword,
                        "similarity": float(similarity),
                    })

            # 步骤5：存在违规则推送告警
            if violations:
                # 构建告警内容
                keywords_found = [v["matched_keyword"] for v in violations]
                content = (
                    f"检测到横幅违规，包含关键词: {', '.join(keywords_found)}"
                )

                # 取最高置信度
                max_confidence = max(v["confidence"] for v in violations)

                # 推送告警
                alarm_time = datetime.now()
                event_id = generate_message_id()

                success = await self._push_alarm(
                    alarm_time=alarm_time,
                    event_id=event_id,
                    content=content,
                    source_id=source_id,
                    confidence=max_confidence,
                    violations=violations,
                )

                if success:
                    # 更新告警时间
                    self._last_alarm_time[source_id] = current_time

                    elapsed = time.time() - start_time
                    logger.info(
                        f"[BannerRecognizer] 横幅违规识别成功: "
                        f"source_id={source_id}, 关键词={keywords_found}, "
                        f"耗时={elapsed:.2f}s"
                    )

                    return {
                        "event_id": event_id,
                        "alarm_time": alarm_time.isoformat(),
                        "source_id": source_id,
                        "content": content,
                        "confidence": max_confidence,
                        "violations": violations,
                        "elapsed_time": elapsed,
                    }

            elapsed = time.time() - start_time
            logger.debug(
                f"[BannerRecognizer] 识别完成，无违规: "
                f"source_id={source_id}, 耗时={elapsed:.2f}s"
            )

            return None

        except Exception as e:
            logger.error(
                f"[BannerRecognizer] 横幅识别异常: {e}",
                extra={"source_id": source_id}
            )
            return None

    async def _push_alarm(
        self,
        alarm_time: datetime,
        event_id: str,
        content: str,
        source_id: str,
        confidence: float,
        violations: List[Dict[str, Any]],
    ) -> bool:
        """
        推送横幅违规告警到消息队列

        Args:
            alarm_time: 告警时间
            event_id: 事件ID
            content: 告警内容
            source_id: 视频源ID
            confidence: 置信度
            violations: 违规详情列表

        Returns:
            bool: 推送是否成功
        """
        try:
            producer = await get_producer()

            # 准备消息（包含横幅坐标、OCR文字、匹配关键词）
            message = {
                "alarm_time": alarm_time.isoformat(),
                "event_id": event_id,
                "alarm_type": "banner",
                "content": content,
                "message_id": generate_message_id(),
                "source_id": source_id,
                "confidence": confidence,
                # 横幅详细信息
                "banner_info": {
                    "violations": violations,
                    "texts": [v["text"] for v in violations],
                    "keywords": [v["matched_keyword"] for v in violations],
                }
            }

            success = await producer.publish_message(
                AlarmQueue.WARNING_BANNER.value,
                message
            )

            return success

        except Exception as e:
            logger.error(
                f"[BannerRecognizer] 推送告警失败: {e}",
                extra={"source_id": source_id, "event_id": event_id}
            )
            return False

    def set_alarm_cooldown(self, cooldown: int) -> None:
        """
        设置告警冷却时间

        Args:
            cooldown: 冷却时间（秒）
        """
        self._alarm_cooldown = cooldown
        logger.info(f"[BannerRecognizer] 告警冷却时间设置为: {cooldown}s")

    def set_keywords(self, keywords: List[str]) -> None:
        """
        设置违规关键词列表

        Args:
            keywords: 关键词列表
        """
        self._keywords = keywords
        logger.info(f"[BannerRecognizer] 关键词已更新: {len(keywords)}个")

    def get_keywords(self) -> List[str]:
        """
        获取当前违规关键词列表

        Returns:
            List[str]: 关键词列表
        """
        return self._keywords.copy()


# 全局识别器实例
_recognizer: Optional[BannerRecognizer] = None


def get_banner_recognizer() -> BannerRecognizer:
    """
    获取全局横幅识别器实例

    Returns:
        BannerRecognizer: 横幅识别器
    """
    global _recognizer

    if _recognizer is None:
        _recognizer = BannerRecognizer()
        logger.info("[BannerRecognizer] 创建全局识别器实例")

    return _recognizer
