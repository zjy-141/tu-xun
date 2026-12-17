#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 gin 路由与 Go DTO 生成 openapi.json（OpenAPI 3.0.3）。

用法（仓库根目录）：
    python docs/gen_openapi.py

契约来源（改动服务端后需同步本脚本再重新生成）：
  * router/router.go          —— 路由全集、HTTP 方法、鉴权等级
  * service/struct.go         —— 请求/响应 DTO 与 binding 约束
  * common/error.go           —— 错误码 → HTTP 状态码映射
  * router/init.go            —— X-Session-Id 中间件注册
  * config/default.go         —— Session/CORS 配置

本脚本生成的 openapi.json 是独立契约文件；仓库既有的 apifox-import.json
与 api.md 不受影响。脚本自带结构自检（$ref 可解析、operationId 唯一）。
仅依赖标准库。
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "openapi.json"

# ======================================================================
# schema 片段构造器
# ======================================================================


def ref(name):
    return {"$ref": "#/components/schemas/" + name}


def s_str(**kw):
    d = {"type": "string"}
    d.update(kw)
    return d


def s_int32(**kw):
    d = {"type": "integer", "format": "int32"}
    d.update(kw)
    return d


def s_int64(**kw):
    d = {"type": "integer", "format": "int64"}
    d.update(kw)
    return d


def s_num(**kw):
    d = {"type": "number", "format": "double"}
    d.update(kw)
    return d


def s_bool(**kw):
    d = {"type": "boolean"}
    d.update(kw)
    return d


def s_dt(**kw):
    d = {"type": "string", "format": "date-time"}
    d.update(kw)
    return d


def s_bin(**kw):
    d = {"type": "string", "format": "binary"}
    d.update(kw)
    return d


def s_obj(props=None, required=(), **kw):
    d = {"type": "object"}
    if props is not None:
        d["properties"] = props
    if required:
        d["required"] = list(required)
    d.update(kw)
    return d


def s_arr(items, **kw):
    d = {"type": "array", "items": items}
    d.update(kw)
    return d


def nullable(schema):
    """Go 指针字段无 omitempty 时序列化为 null。

    OpenAPI 3.0 中 `$ref` 的兄弟关键字会被忽略，故引用类型改用 allOf 包裹。
    """
    if "$ref" in schema:
        return {"allOf": [schema], "nullable": True}
    d = dict(schema)
    d["nullable"] = True
    return d


SCHEMAS = {}


def add(name, schema):
    SCHEMAS[name] = schema
    return name


# ======================================================================
# components.schemas
# ======================================================================

add(
    "ApiResponse",
    s_obj(
        {
            "success": s_bool(description="请求是否成功"),
            "message": s_str(description="失败时为错误描述，成功时为空字符串"),
            "code": s_int64(description="业务错误码，成功为 0（见公共错误码表）"),
        },
        required=["success", "message", "code"],
        description="统一响应信封。具体接口在其上追加 `resp` 字段（见各 `Resp_*` schema）。",
    ),
)

add(
    "StandardErrorResponse",
    s_obj(
        {
            "success": s_bool(description="固定为 false"),
            "resp": {"nullable": True, "description": "固定为 null"},
            "message": s_str(description="形如「参数错误: ...」，前缀取自错误码表"),
            "code": s_int64(description="业务错误码"),
        },
        required=["success", "resp", "message", "code"],
        description="失败响应。由 middleware.Error 统一输出，HTTP 状态码由错误类型决定。",
    ),
)

add(
    "ResponseIS",
    s_obj(
        {
            "id": s_int64(description="新建或更新的资源 ID"),
            "status": s_str(description="资源状态，取值随资源类型而定"),
            "verify_code": s_str(description="核销码，仅兑换类接口返回"),
        },
        required=["id", "status"],
        description="创建/更新/审核类操作的标准响应体。",
    ),
)

add(
    "Location",
    s_obj(
        {
            "longitude": s_num(description="经度"),
            "latitude": s_num(description="纬度"),
            "coord_type": s_str(description="坐标系", enum=["wgs84", "gcj02"]),
        },
        required=["longitude", "latitude", "coord_type"],
        description="地理位置坐标。",
    ),
)

add(
    "Media",
    s_obj(
        {
            "origin_url": s_str(description="原图完整 URL（私有对象存储时可能为有时效的签名 URL）"),
            "thumb_url": s_str(description="缩略图完整 URL"),
            "width": s_int32(description="宽度（像素）"),
            "height": s_int32(description="高度（像素）"),
        },
        required=["width", "height"],
        description="媒体对象。URL 由后端下发，客户端须视为不透明字符串，不得自行拼接或长期持久化。",
    ),
)

add(
    "UserBrief",
    s_obj(
        {
            "id": s_int64(description="用户 ID"),
            "nickname": s_str(description="昵称"),
            "avatar": s_str(description="头像完整 URL，未设置时为空字符串"),
        },
        required=["id", "nickname", "avatar"],
        description="嵌套使用的用户摘要。",
    ),
)

add(
    "ActivityBrief",
    s_obj(
        {
            "id": s_int64(description="活动 ID"),
            "title": s_str(description="活动标题"),
            "start_time": nullable(s_dt(description="开始时间，未设置为 null")),
            "end_time": nullable(s_dt(description="结束时间，未设置为 null")),
        },
        required=["id", "title", "start_time", "end_time"],
        description="嵌套使用的活动摘要。",
    ),
)

add(
    "PhotoBrief",
    s_obj(
        {
            "id": s_int64(description="题目 ID"),
            "title": s_str(description="题目标题"),
            "image": ref("Media"),
        },
        required=["id", "title", "image"],
        description="嵌套使用的题目摘要。",
    ),
)

add(
    "UserSummary",
    s_obj(
        {
            "id": s_int64(description="用户 ID"),
            "netid": s_str(description="学校统一认证 NetID"),
            "username": s_str(description="姓名"),
            "nickname": s_str(description="昵称"),
            "avatar": s_str(description="头像完整 URL"),
            "level": s_int32(description="权限等级", enum=[1, 2, 3]),
            "score_count": s_int32(description="当前积分余额"),
            "status": s_str(description="账号状态", enum=["active", "banned"]),
            "nickname_edits_remaining": s_int32(description="剩余昵称修改次数"),
            "avatar_edits_remaining": s_int32(description="剩余头像修改次数"),
        },
        required=[
            "id",
            "netid",
            "username",
            "nickname",
            "avatar",
            "level",
            "score_count",
            "status",
            "nickname_edits_remaining",
            "avatar_edits_remaining",
        ],
        description="用户信息。`level` 与 `status` 相互独立：封禁不改变等级，调级不改变状态。",
    ),
)

add(
    "LoginResult",
    {
        "allOf": [
            ref("UserSummary"),
            s_obj(
                {"session_id": s_str(description="跨端鉴权凭据，回传于 X-Session-Id 请求头")},
                required=["session_id"],
            ),
        ],
        "description": "登录成功响应。除写入 Cookie 会话外，另返回 session_id 供小程序/跨域端使用。",
    },
)

add(
    "UpdateNicknameResponse",
    s_obj(
        {
            "nickname": s_str(description="更新后的昵称"),
            "nickname_edits_remaining": s_int32(description="剩余昵称修改次数"),
        },
        required=["nickname", "nickname_edits_remaining"],
    ),
)

add(
    "UploadAvatarResponse",
    s_obj(
        {
            "avatar": s_str(description="新头像完整 URL"),
            "avatar_edits_remaining": s_int32(description="剩余头像修改次数"),
        },
        required=["avatar", "avatar_edits_remaining"],
    ),
)

add(
    "ActivityCard",
    s_obj(
        {
            "id": s_int64(description="活动 ID"),
            "title": s_str(description="活动标题"),
            "cover_image": ref("Media"),
            "description": s_str(description="活动描述"),
            "start_time": s_dt(description="开始时间"),
            "end_time": s_dt(description="结束时间"),
            "photo_count": s_int32(description="活动下已过审题目数"),
        },
        required=[
            "id",
            "title",
            "cover_image",
            "description",
            "start_time",
            "end_time",
            "photo_count",
        ],
        description="活动卡片，客户端与管理端共用。",
    ),
)

add(
    "ActivityCardPage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("ActivityCard"))},
        required=["total", "list"],
    ),
)

add(
    "PhotoCard",
    s_obj(
        {
            "id": s_int64(description="题目 ID"),
            "activity": ref("ActivityBrief"),
            "author": ref("UserBrief"),
            "title": s_str(description="题目标题"),
            "image": ref("Media"),
            "likes_count": s_int32(description="点赞数"),
            "liked": s_bool(description="当前请求者是否已点赞；未登录时恒为 false"),
            "solved": s_bool(description="当前请求者是否已破解；未登录时恒为 false"),
            "created_at": nullable(s_dt(description="创建时间")),
        },
        required=[
            "id",
            "activity",
            "author",
            "title",
            "image",
            "likes_count",
            "liked",
            "solved",
            "created_at",
        ],
    ),
)

add(
    "PhotoCardPage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("PhotoCard"))},
        required=["total", "list"],
    ),
)

add(
    "PhotoDetail",
    s_obj(
        {
            "id": s_int64(description="题目 ID"),
            "activity": ref("ActivityBrief"),
            "author": ref("UserBrief"),
            "title": s_str(description="题目标题"),
            "description": s_str(description="题目描述"),
            "image": ref("Media"),
            "location": nullable(ref("Location")),
            "solved": s_bool(description="当前请求者是否已破解"),
            "solved_count": s_int32(description="破解人数"),
            "attempts_count": s_int32(description="总作答次数"),
            "user_attempts_count": s_int32(description="当前请求者的作答次数"),
            "likes_count": s_int32(description="点赞数"),
            "liked": s_bool(description="当前请求者是否已点赞"),
            "created_at": nullable(s_dt(description="创建时间")),
            "status": s_str(description="审核状态", enum=["pending", "approved", "rejected"]),
        },
        required=[
            "id",
            "activity",
            "author",
            "title",
            "description",
            "image",
            "location",
            "solved",
            "solved_count",
            "attempts_count",
            "user_attempts_count",
            "likes_count",
            "liked",
            "created_at",
            "status",
        ],
        description="题目详情。`location` 为真实拍摄坐标，未破解用户是否下发由服务端策略决定。",
    ),
)

add(
    "UserPhotoCard",
    s_obj(
        {
            "id": s_int64(description="题目 ID"),
            "activity": ref("ActivityBrief"),
            "title": s_str(description="题目标题"),
            "image": ref("Media"),
            "attempts_count": s_int32(description="被作答次数"),
            "solved_count": s_int32(description="被破解次数"),
            "status": s_str(description="审核状态", enum=["pending", "approved", "rejected"]),
            "created_at": nullable(s_dt(description="投稿时间")),
        },
        required=[
            "id",
            "activity",
            "title",
            "image",
            "attempts_count",
            "solved_count",
            "status",
            "created_at",
        ],
        description="我的投稿卡片。",
    ),
)

add(
    "UserPhotoCardPage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("UserPhotoCard"))},
        required=["total", "list"],
    ),
)

add(
    "UserPhotoDetail",
    s_obj(
        {
            "id": s_int64(description="题目 ID"),
            "activity": ref("ActivityBrief"),
            "title": s_str(description="题目标题"),
            "description": s_str(description="题目描述"),
            "image": ref("Media"),
            "location": ref("Location"),
            "status": s_str(description="审核状态", enum=["pending", "rejected"]),
            "reject_reason": s_str(description="驳回原因，未驳回时为空字符串"),
            "created_at": nullable(s_dt(description="投稿时间")),
        },
        required=[
            "id",
            "activity",
            "title",
            "description",
            "image",
            "location",
            "status",
            "reject_reason",
            "created_at",
        ],
        description="我的投稿详情，仅在 pending/rejected 状态下返回。",
    ),
)

add(
    "AttemptRecord",
    s_obj(
        {
            "id": s_int64(description="作答 ID"),
            "image": ref("Media"),
            "location": ref("Location"),
            "status": s_str(description="作答状态", enum=["pending", "solved", "unsolved"]),
            "reject_reason": s_str(description="驳回原因，仅 unsolved 时返回"),
            "created_at": nullable(s_dt(description="作答时间")),
        },
        required=["id", "image", "location", "status", "created_at"],
        description="作答记录（用于某题目下的作答列表）。",
    ),
)

add(
    "AttemptRecordPage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("AttemptRecord"))},
        required=["total", "list"],
    ),
)

add(
    "UserAttemptCard",
    s_obj(
        {
            "id": s_int64(description="作答 ID"),
            "photo": ref("PhotoBrief"),
            "user_attempts_count": s_int32(description="对同一题目的作答次数"),
            "status": s_str(description="作答状态", enum=["pending", "solved", "unsolved"]),
            "created_at": nullable(s_dt(description="作答时间")),
        },
        required=["id", "photo", "user_attempts_count", "status", "created_at"],
    ),
)

add(
    "UserAttemptCardPage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("UserAttemptCard"))},
        required=["total", "list"],
    ),
)

add(
    "SolveItem",
    s_obj(
        {
            "id": s_int64(description="作答 ID"),
            "author": ref("UserBrief"),
            "image": ref("Media"),
            "location": ref("Location"),
            "likes_count": s_int32(description="点赞数"),
            "liked": s_bool(description="当前请求者是否已点赞"),
            "created_at": nullable(s_dt(description="破解时间")),
        },
        required=["id", "author", "image", "location", "likes_count", "liked", "created_at"],
        description="破解记录项，仅包含已判定为 solved 的作答。",
    ),
)

add(
    "SolveItemPage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("SolveItem"))},
        required=["total", "list"],
    ),
)

add(
    "CommentItem",
    s_obj(
        {
            "id": s_int64(description="评论 ID"),
            "author": ref("UserBrief"),
            "content": s_str(description="评论正文"),
            "likes_count": s_int32(description="点赞数"),
            "liked": s_bool(description="当前请求者是否已点赞"),
            "created_at": nullable(s_dt(description="发表时间")),
        },
        required=["id", "author", "content", "likes_count", "liked", "created_at"],
    ),
)

add(
    "CommentItemPage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("CommentItem"))},
        required=["total", "list"],
    ),
)

add(
    "LikeResult",
    s_obj(
        {
            "liked": s_bool(description="切换后的点赞状态"),
            "likes_count": s_int64(description="切换后的点赞总数"),
        },
        required=["liked", "likes_count"],
        description="点赞切换结果。接口幂等：重复调用在同一状态下不产生额外变化。",
    ),
)

add(
    "ScoreLogItem",
    s_obj(
        {
            "id": s_int64(description="流水 ID"),
            "delta": s_int32(description="积分变动值，正为获得、负为消耗"),
            "balance": s_int32(description="变动后余额"),
            "reason": s_str(description="变动原因"),
            "related_id": s_int64(description="关联业务对象 ID"),
            "related_type": s_str(description="关联业务对象类型"),
            "related_title": nullable(s_str(description="关联业务对象标题")),
            "created_at": nullable(s_dt(description="发生时间")),
        },
        required=[
            "id",
            "delta",
            "balance",
            "reason",
            "related_id",
            "related_type",
            "related_title",
            "created_at",
        ],
    ),
)

add(
    "ScoreLogPage",
    s_obj(
        {
            "total": s_int64(description="总条数"),
            "list": s_arr(ref("ScoreLogItem")),
            "total_income": s_int32(description="统计区间内累计获得"),
            "total_expense": s_int32(description="统计区间内累计消耗"),
        },
        required=["total", "list", "total_income", "total_expense"],
    ),
)

add(
    "GoodItem",
    s_obj(
        {
            "id": s_int64(description="奖品 ID"),
            "name": s_str(description="奖品名称"),
            "description": s_str(description="奖品描述"),
            "image": ref("Media"),
            "score_price": s_int32(description="兑换所需积分"),
            "stock": s_int32(description="剩余库存"),
            "status": s_str(description="上架状态", enum=["in_store", "out_store"]),
            "created_at": nullable(s_dt(description="创建时间")),
        },
        required=[
            "id",
            "name",
            "description",
            "image",
            "score_price",
            "stock",
            "status",
            "created_at",
        ],
        description="奖品列表项，客户端与管理端共用。",
    ),
)

add(
    "GoodItemPage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("GoodItem"))},
        required=["total", "list"],
    ),
)

add(
    "GoodBrief",
    s_obj(
        {
            "id": s_int64(description="奖品 ID"),
            "name": s_str(description="奖品名称"),
            "image": ref("Media"),
            "score_price": s_int32(description="兑换所需积分"),
        },
        required=["id", "name", "image", "score_price"],
        description="兑换记录中的奖品摘要。",
    ),
)

add(
    "ExchangeItem",
    s_obj(
        {
            "id": s_int64(description="兑换记录 ID"),
            "good": ref("GoodBrief"),
            "quantity": s_int32(description="兑换数量"),
            "score_cost": s_int32(description="消耗积分总额"),
            "status": s_str(description="兑换状态", enum=["pending", "verified", "cancelled"]),
            "verify_code": s_str(description="核销码"),
            "exchange_at": nullable(s_dt(description="核销时间，未核销为 null")),
            "created_at": nullable(s_dt(description="兑换时间")),
        },
        required=[
            "id",
            "good",
            "quantity",
            "score_cost",
            "status",
            "verify_code",
            "exchange_at",
            "created_at",
        ],
    ),
)

add(
    "ExchangeItemPage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("ExchangeItem"))},
        required=["total", "list"],
    ),
)

add(
    "AnnouncementListItem",
    s_obj(
        {
            "id": s_int64(description="通知 ID"),
            "title": s_str(description="通知标题"),
            "content_preview": s_str(description="正文摘要"),
            "is_read": s_bool(description="当前用户是否已读"),
            "created_at": nullable(s_dt(description="发布时间")),
        },
        required=["id", "title", "content_preview", "is_read", "created_at"],
    ),
)

add(
    "AnnouncementPage",
    s_obj(
        {
            "total": s_int64(description="总条数"),
            "list": s_arr(ref("AnnouncementListItem")),
            "unread_count": s_int64(description="未读总数"),
        },
        required=["total", "list", "unread_count"],
        description="客户端通知分页，附带未读总数。",
    ),
)

add(
    "AnnouncementDetail",
    s_obj(
        {
            "id": s_int64(description="通知 ID"),
            "title": s_str(description="通知标题"),
            "content": s_str(description="通知正文"),
            "image": ref("Media"),
            "related_type": s_str(description="关联业务类型", enum=["activity"]),
            "related_id": s_int64(description="关联业务对象 ID"),
            "is_read": s_bool(description="读取本详情后即为 true"),
            "created_at": nullable(s_dt(description="发布时间")),
        },
        required=["id", "title", "content", "is_read", "created_at"],
        description="客户端通知详情。读取本接口会将该通知标记为已读。",
    ),
)

add(
    "AdminAnnouncementListItem",
    s_obj(
        {
            "id": s_int64(description="通知 ID"),
            "title": s_str(description="通知标题"),
            "content_preview": s_str(description="正文摘要"),
            "read_count": s_int64(description="已读人数"),
            "created_at": nullable(s_dt(description="发布时间")),
        },
        required=["id", "title", "content_preview", "read_count", "created_at"],
    ),
)

add(
    "AdminAnnouncementPage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("AdminAnnouncementListItem"))},
        required=["total", "list"],
    ),
)

add(
    "AdminAnnouncementDetail",
    s_obj(
        {
            "id": s_int64(description="通知 ID"),
            "title": s_str(description="通知标题"),
            "content": s_str(description="通知正文"),
            "image": ref("Media"),
            "related_type": s_str(description="关联业务类型", enum=["activity"]),
            "related_id": s_int64(description="关联业务对象 ID"),
            "read_count": s_int64(description="已读人数"),
            "created_at": nullable(s_dt(description="发布时间")),
        },
        required=["id", "title", "content", "read_count", "created_at"],
        description="管理端通知详情，读取不改变已读状态。",
    ),
)

add(
    "InteractionMessage",
    s_obj(
        {
            "id": s_int64(description="消息 ID"),
            "type": s_str(description="互动类型", enum=["like", "comment"]),
            "user": ref("UserBrief"),
            "related_type": s_str(description="被互动的对象类型", enum=["photo", "comment", "attempt"]),
            "related_id": s_int64(description="被互动对象 ID"),
            "photo_id": s_int64(description="所属题目 ID，便于前端跳转"),
            "content": s_str(description="消息文案或评论摘要"),
            "is_read": s_bool(description="是否已读"),
            "created_at": nullable(s_dt(description="产生时间")),
        },
        required=[
            "id",
            "type",
            "user",
            "related_type",
            "related_id",
            "photo_id",
            "content",
            "is_read",
            "created_at",
        ],
    ),
)

add(
    "InteractionMessagePage",
    s_obj(
        {
            "total": s_int64(description="总条数"),
            "list": s_arr(ref("InteractionMessage")),
            "unread_count": s_int64(description="未读总数"),
        },
        required=["total", "list", "unread_count"],
    ),
)

add(
    "ContentBlock",
    s_obj(
        {
            "key": s_str(description="内容位标识"),
            "content": s_str(description="内容正文"),
            "related_id": s_int64(description="关联业务对象 ID，无关联为 0"),
            "version": s_int32(description="版本号，每次更新递增"),
            "updated_at": nullable(s_dt(description="最后更新时间")),
        },
        required=["key", "content", "related_id", "version", "updated_at"],
        description="可运营的内容位（如首页文案、协议等）。",
    ),
)

add(
    "FeedbackItem",
    s_obj(
        {
            "id": s_int64(description="反馈 ID"),
            "user": ref("UserBrief"),
            "title": s_str(description="反馈标题"),
            "type": s_int32(description="反馈类型", enum=[1, 2, 3, 4]),
            "status": s_str(description="处理状态", enum=["pending", "resolved"]),
            "created_at": nullable(s_dt(description="提交时间")),
        },
        required=["id", "user", "title", "type", "status", "created_at"],
    ),
)

add(
    "FeedbackPage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("FeedbackItem"))},
        required=["total", "list"],
    ),
)

add(
    "FeedbackMedia",
    s_obj(
        {
            "id": s_int64(description="附件 ID"),
            "origin_url": s_str(description="原文件完整 URL"),
            "thumb_url": s_str(description="缩略图完整 URL"),
            "width": nullable(s_int32(description="宽度，非图片为 null")),
            "height": nullable(s_int32(description="高度，非图片为 null")),
            "media_type": s_int32(description="媒体类型"),
        },
        required=["id", "origin_url", "width", "height", "media_type"],
    ),
)

add(
    "FeedbackDetail",
    s_obj(
        {
            "id": s_int64(description="反馈 ID"),
            "user": ref("UserBrief"),
            "title": s_str(description="反馈标题"),
            "content": s_str(description="反馈正文"),
            "type": s_int32(description="反馈类型", enum=[1, 2, 3, 4]),
            "phone": s_str(description="联系电话"),
            "status": s_str(description="处理状态", enum=["pending", "resolved"]),
            "media_file": ref("FeedbackMedia"),
            "created_at": nullable(s_dt(description="提交时间")),
        },
        required=[
            "id",
            "user",
            "title",
            "content",
            "type",
            "phone",
            "status",
            "media_file",
            "created_at",
        ],
    ),
)

add(
    "AdminPhotoListItem",
    s_obj(
        {
            "id": s_int64(description="题目 ID"),
            "activity": ref("ActivityBrief"),
            "author": ref("UserBrief"),
            "title": s_str(description="题目标题"),
            "description": s_str(description="题目描述"),
            "image": ref("Media"),
            "location": ref("Location"),
            "attempts_count": s_int32(description="作答次数"),
            "solved_count": s_int32(description="破解人数"),
            "likes_count": s_int32(description="点赞数"),
            "status": s_str(description="审核状态", enum=["pending", "approved", "rejected"]),
            "reject_reason": s_str(description="驳回原因，仅 rejected 时返回"),
            "created_at": nullable(s_dt(description="投稿时间")),
        },
        required=[
            "id",
            "activity",
            "author",
            "title",
            "description",
            "image",
            "location",
            "attempts_count",
            "solved_count",
            "likes_count",
            "status",
            "created_at",
        ],
        description="管理端题目列表项，含投稿人、坐标与审核状态。",
    ),
)

add(
    "AdminPhotoListPage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("AdminPhotoListItem"))},
        required=["total", "list"],
    ),
)

add(
    "AdminAttemptPhotoBrief",
    s_obj(
        {
            "id": s_int64(description="题目 ID"),
            "title": s_str(description="题目标题"),
            "image": ref("Media"),
            "location": ref("Location"),
        },
        required=["id", "title", "image", "location"],
        description="管理端作答列表中的题目摘要，含标准答案坐标。",
    ),
)

add(
    "AdminAttemptListItem",
    s_obj(
        {
            "id": s_int64(description="作答 ID"),
            "user": ref("UserBrief"),
            "photo": ref("AdminAttemptPhotoBrief"),
            "guess_image": ref("Media"),
            "guess_location": ref("Location"),
            "status": s_str(description="作答状态", enum=["pending", "solved", "unsolved"]),
            "reject_reason": s_str(description="驳回原因，仅 unsolved 时返回"),
            "created_at": nullable(s_dt(description="作答时间")),
        },
        required=[
            "id",
            "user",
            "photo",
            "guess_image",
            "guess_location",
            "status",
            "created_at",
        ],
        description="管理端作答列表项，同时给出猜测位置与标准答案位置。",
    ),
)

add(
    "AdminAttemptListPage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("AdminAttemptListItem"))},
        required=["total", "list"],
    ),
)

add(
    "AdminCommentPhotoBrief",
    s_obj(
        {"id": s_int64(description="题目 ID"), "title": s_str(description="题目标题")},
        required=["id", "title"],
    ),
)

add(
    "AdminCommentListItem",
    s_obj(
        {
            "id": s_int64(description="评论 ID"),
            "user": ref("UserBrief"),
            "photo": ref("AdminCommentPhotoBrief"),
            "content": s_str(description="评论正文"),
            "status": s_str(description="审核状态", enum=["pending", "approved", "rejected"]),
            "created_at": nullable(s_dt(description="发表时间")),
        },
        required=["id", "user", "photo", "content", "status", "created_at"],
    ),
)

add(
    "AdminCommentListPage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("AdminCommentListItem"))},
        required=["total", "list"],
    ),
)

add(
    "AdminExchangeItem",
    s_obj(
        {
            "id": s_int64(description="兑换记录 ID"),
            "user": ref("UserBrief"),
            "good": ref("GoodBrief"),
            "quantity": s_int32(description="兑换数量"),
            "score_cost": s_int32(description="消耗积分总额"),
            "status": s_str(description="兑换状态", enum=["pending", "verified", "cancelled"]),
            "verify_code": s_str(description="核销码"),
            "exchange_at": nullable(s_dt(description="核销时间，未核销为 null")),
            "created_at": nullable(s_dt(description="兑换时间")),
        },
        required=[
            "id",
            "user",
            "good",
            "quantity",
            "score_cost",
            "status",
            "verify_code",
            "exchange_at",
            "created_at",
        ],
    ),
)

add(
    "AdminExchangePage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("AdminExchangeItem"))},
        required=["total", "list"],
    ),
)

add(
    "AdminStats",
    s_obj(
        {
            "user_count": s_int64(description="有效（active）用户数"),
            "pending_photo_count": s_int64(description="待审核题目数"),
            "pending_attempt_count": s_int64(description="待审核作答数"),
            "pending_comment_count": s_int64(description="待审核评论数"),
            "pending_feedback_count": s_int64(description="待处理反馈数"),
        },
        required=[
            "user_count",
            "pending_photo_count",
            "pending_attempt_count",
            "pending_comment_count",
            "pending_feedback_count",
        ],
        description="管理端工作台统计。",
    ),
)

add(
    "AdminUserPage",
    s_obj(
        {"total": s_int64(description="总条数"), "list": s_arr(ref("UserSummary"))},
        required=["total", "list"],
    ),
)

# ======================================================================
# 请求体构造
# ======================================================================


def json_body(schema, required=True, description=None):
    b = {"required": required, "content": {"application/json": {"schema": schema}}}
    if description:
        b["description"] = description
    return b


def form_body(props, required=(), description=None):
    b = {
        "required": True,
        "content": {"multipart/form-data": {"schema": s_obj(props, required)}},
    }
    if description:
        b["description"] = description
    return b


# 常用枚举
COORD = ["wgs84", "gcj02"]
PHOTO_STATUS = ["pending", "approved", "rejected"]
ATTEMPT_STATUS = ["pending", "solved", "unsolved"]
EXCHANGE_STATUS = ["pending", "verified", "cancelled"]
ACTIVITY_STATUS_ADMIN = ["not_started", "active", "ended"]

# 查询参数
PAGE = [
    {"name": "page", "in": "query", "required": True,
     "schema": s_int32(minimum=1, example=1),
     "description": "页码，从 1 开始。binding 为 min=1，缺省将被判为参数错误。"},
    {"name": "page_size", "in": "query", "required": True,
     "schema": s_int32(minimum=1, maximum=20, example=10),
     "description": "每页条数，1~20。binding 为 min=1,max=20，缺省将被判为参数错误。"},
]


def q(name, schema, description=None, required=False):
    p = {"name": name, "in": "query", "required": required, "schema": schema}
    if description:
        p["description"] = description
    return p


def p(name, schema=None, description=None):
    return {
        "name": name,
        "in": "path",
        "required": True,
        "schema": schema or s_int64(minimum=1),
        "description": description or "路径参数",
    }


def q_keyword():
    return q("keyword", s_str(maxLength=50), "关键词模糊搜索，最长 50 字符")


def q_user_keyword():
    return q("user_keyword", s_str(maxLength=50), "按用户（昵称/NetID）模糊搜索，最长 50 字符")


# ======================================================================
# 响应构造
# ======================================================================

ERR_DESC = {
    400: "参数错误（code=3）或操作错误（code=5，如库存不足、积分不足、前置条件不满足）",
    401: "未登录或 Session 失效（code=6）",
    403: "权限不足或账号被封禁（code=7）",
    404: "路径 {id} 定位的资源不存在（code=5）",
    409: "冲突（code=8，如重复审核、重复核销、幂等键冲突）",
    429: "触发频率限制（code=9）",
}

ENVELOPES = {}


def envelope(type_name):
    """为某个响应体类型生成/复用一个信封 schema 名。"""
    key = type_name or "Null"
    name = "Resp_" + key
    if name in ENVELOPES:
        return name
    if type_name:
        body = s_obj({"resp": ref(type_name)}, required=["resp"])
    else:
        body = s_obj({"resp": {"nullable": True, "description": "成功时固定为 null"}},
                     required=["resp"])
    ENVELOPES[name] = {
        "allOf": [ref("ApiResponse"), body],
        "description": "统一响应信封"
        + ("，`resp` 为 " + type_name if type_name else "，`resp` 为 null"),
    }
    return name


def json_resp(description, schema_name):
    return {"description": description,
            "content": {"application/json": {"schema": ref(schema_name)}}}


def html_resp(description):
    return {"description": description,
            "content": {"text/html": {"schema": s_str(description="HTML 片段")}}}


def error_responses(codes):
    out = {}
    for code in codes:
        out[str(code)] = json_resp(ERR_DESC[code], "StandardErrorResponse")
    return out


def op(tags, summary, operation_id, *, security="auth", description=None,
       params=(), body=None, ok=None, ok_status=200, ok_desc="成功",
       errors=(400, 401, 403), html_ok=False, html_codes=(),
       deprecated=False, extra_responses=None, extensions=None):
    """组装一个 operation。ok 为响应体 schema 名，None 表示 resp 为 null。"""
    o = {"tags": [tags], "summary": summary, "operationId": operation_id}
    if description:
        o["description"] = description
    if deprecated:
        o["deprecated"] = True
    if extensions:
        o.update(extensions)
    o["security"] = SECURITY[security]
    if params:
        o["parameters"] = list(params)
    if body:
        o["requestBody"] = body

    responses = {}
    if html_ok:
        responses[str(ok_status)] = html_resp(ok_desc)
        for c in html_codes:
            responses[str(c)] = html_resp(ERR_DESC[c])
    else:
        responses[str(ok_status)] = json_resp(ok_desc, envelope(ok))
    responses.update(error_responses(errors))
    if extra_responses:
        responses.update(extra_responses)
    o["responses"] = responses
    return o


SECURITY = {
    "public": [],
    "auth": [{"cookieAuth": []}, {"sessionIdAuth": []}],
    "optional": [{"cookieAuth": []}, {"sessionIdAuth": []}, {}],
}

# ======================================================================
# paths
# ======================================================================

PATHS = {}


def route(path, method, operation):
    PATHS.setdefault(path, {})[method] = operation


# ---------------------------- 测试 ----------------------------
# 注意：该路由在 router/router.go 中已被注释（`// apiRouter.GET("/test/login", ...)`），
# 当前部署不会响应。controller.Test.Login 与 service.TestSvc.TestLogin 仍然存在，
# 故按用户要求保留契约条目，便于需要时直接启用。
route(
    "/test/login", "get",
    op("测试", "测试登录", "testLogin",
       security="public", ok="LoginResult",
       deprecated=True,
       extensions={"x-enabled": False},
       description=(
           "**当前未启用**：该路由在 `router/router.go` 中被注释，实际请求将返回 404。"
           "保留此条目以便需要时快速启用。\n\n"
           "开启方式：取消 `router/router.go` 中 `apiRouter.GET(\"/test/login\", ctr.Test.Login)` "
           "的注释，并将环境变量 `TEST_PASSWORD` 从默认值 `disabled` 改为其它值；"
           "`TEST_PASSWORD` 保持为 `disabled` 时，本接口的密码快捷通道整体关闭。\n\n"
           "按 NetID 模拟指定账号一键登录，用于开发与测试环境，生产环境必须关闭。\n\n"
           "**注意失败语义**：本接口不使用统一 JSON 错误信封。无论参数校验失败、密码不匹配，"
           "还是目标 NetID 不存在，一律返回 `302` 并跳转到 `ONLINE_CALLBACK`，"
           "不返回任何 JSON 错误体。只有登录成功才返回 `200` 与 JSON。\n\n"
           "成功后行为与正式登录一致：写入 Cookie 会话、下发 `session_id`，"
           "且**不会校验账号是否被封禁**（与 `/user/logincallback` 不同）。"
       ),
       params=[
           q("netid", s_int64(description="要登录用户的 NetID，须为整数"),
             "目标账号的 NetID。binding 为 required，缺失或为 0 都会触发 302 跳转。",
             required=True),
           q("password", s_str(), "测试登录密码，须与后端 TEST_PASSWORD 一致", required=True),
       ],
       errors=(),
       extra_responses={
           "302": {
               "description": "参数校验失败、密码不匹配或目标账号不存在时，跳转到 ONLINE_CALLBACK"
                              "（默认 `127.0.0.1:8088`）。该路径不返回 JSON 错误体。",
               "headers": {
                   "Location": {
                       "schema": s_str(format="uri"),
                       "description": "重定向目标，取自环境变量 ONLINE_CALLBACK",
                   }
               },
           }
       }),
)

# ---------------------------- 认证（OAuth 跳板） ----------------------------
route(
    "/auth/oauth/start", "get",
    op("认证", "小程序 web-view 登录入口", "mpOAuthStart",
       security="public", html_ok=True, ok_desc="返回空白页 HTML，通过 location.replace 瞬切到统一认证授权页",
       html_codes=(400,), errors=()),
)

route(
    "/auth/oauth/callback", "get",
    op("认证", "统一认证回跳换取会话", "mpOAuthCallback",
       security="public", html_ok=True,
       ok_desc="返回注入 session_id 的 HTML，由微信 jssdk 回传给原生小程序页",
       html_codes=(400, 403), errors=()),
    )

PATHS["/auth/oauth/callback"]["get"]["parameters"] = [
    q("code", s_str(), "统一认证返回的授权码，必填"),
    q("state", s_str(), "防重放状态值，需与 start 阶段一致"),
    q("error", s_str(), "IdP 返回的错误码"),
    q("error_description", s_str(), "IdP 返回的错误描述"),
]

route(
    "/auth/oauth/logout", "get",
    op("认证", "小程序 web-view 登出入口", "mpOAuthLogout",
       security="public", html_ok=True, ok_desc="返回空白页 HTML，瞬切到统一认证登出地址",
       html_codes=(400,), errors=()),
)

route(
    "/auth/oauth/logout-done", "get",
    op("认证", "统一认证登出完成回跳", "mpOAuthLogoutDone",
       security="public", html_ok=True,
       ok_desc="返回 HTML，由微信 jssdk 切回小程序「我的」页", errors=()),
)

# ---------------------------- 用户 ----------------------------
route(
    "/user/logincallback", "get",
    op("用户", "Web/管理端登录回调", "userLoginCallback",
       security="public", ok="LoginResult",
       description="浏览器侧登录回调。校验 redirect_uri 白名单后换取用户信息、写入会话，"
                   "并额外下发 session_id 供 X-Session-Id 跨端鉴权。",
       params=[
           q("code", s_str(), "统一认证授权码", required=True),
           q("redirect_uri", s_str(format="uri"), "回调地址，必须在服务端白名单内", required=True),
       ],
       errors=(400, 401, 403)),
)

route(
    "/user/logout", "delete",
    op("用户", "登出", "userLogout",
       security="public", ok=None,
       description="清除 Cookie 会话与其对应的 X-Session-Id 服务端映射。未登录时调用同样返回成功。",
       errors=(400,)),
)

route(
    "/user/info", "get",
    op("用户", "获取当前登录用户信息", "getUserInfo",
       security="auth", ok="UserSummary"),
)

route(
    "/user/nickname", "put",
    op("用户", "修改昵称", "updateUserNickname",
       security="auth", ok="UpdateNicknameResponse",
       body=json_body(s_obj(
           {"nickname": s_str(maxLength=10, description="新昵称，1~10 字符")},
           required=["nickname"])),
       errors=(400, 401, 403)),
)

AVATAR_BODY = form_body(
    {"avatar": s_bin(description="头像图片文件")},
    required=["avatar"],
    description="multipart/form-data，字段名固定为 `avatar`。",
)

route(
    "/user/avatar", "put",
    op("用户", "上传头像（PUT）", "uploadUserAvatarPut",
       security="auth", ok="UploadAvatarResponse", body=AVATAR_BODY,
       errors=(400, 401, 403)),
)

route(
    "/user/avatar", "post",
    op("用户", "上传头像（POST）", "uploadUserAvatarPost",
       security="auth", ok="UploadAvatarResponse", body=AVATAR_BODY,
       errors=(400, 401, 403)),
)

# ---------------------------- 活动 ----------------------------
route(
    "/activity", "get",
    op("活动", "活动卡片列表", "listActivities",
       security="public", ok="ActivityCardPage", params=PAGE + [
           q("status", s_str(enum=["active", "ended"]), "按活动状态筛选"),
           q_keyword(),
       ],
       errors=(400,)),
)

# ---------------------------- 图寻题目 ----------------------------
route(
    "/photos", "get",
    op("图寻题目", "题目卡片列表", "listPhotos",
       security="optional", ok="PhotoCardPage",
       description="公开接口。若携带有效会话，返回体中的 `liked`/`solved` 会依据该用户填充；"
                   "未登录时两者恒为 false。",
       params=PAGE + [
           q("activity_id", s_int64(), "按活动筛选"),
           q("activity_status", s_str(enum=["active", "ended"]), "按活动状态筛选"),
           q("solved", s_bool(), "true 只看已破解，false 只看未破解，缺省不筛选"),
           q("sort_by", s_str(enum=["created_at", "hot"]), "排序方式，缺省按创建时间"),
           q_keyword(),
       ],
       errors=(400,)),
)

route(
    "/photos", "post",
    op("图寻题目", "投稿图寻题目", "createPhoto",
       security="auth", ok="ResponseIS", ok_status=201, ok_desc="投稿成功，题目进入待审核",
       body=form_body(
           {
               "activity_id": s_int64(description="所属活动 ID"),
               "title": s_str(maxLength=20, description="题目标题，最长 20 字符"),
               "description": s_str(maxLength=50, description="题目描述，最长 50 字符"),
               "image_file": s_bin(description="题目图片文件"),
               "longitude": s_num(description="拍摄点经度"),
               "latitude": s_num(description="拍摄点纬度"),
               "coord_type": s_str(enum=COORD, description="坐标系类型"),
           },
           required=["activity_id", "title", "image_file", "longitude", "latitude", "coord_type"],
       ),
       errors=(400, 401, 403)),
)

route(
    "/photos/user", "get",
    op("图寻题目", "我的投稿列表", "listMyPhotos",
       security="auth", ok="UserPhotoCardPage",
       params=PAGE + [
           q("activity_id", s_int64(), "按活动筛选"),
           q("status", s_str(enum=PHOTO_STATUS), "按审核状态筛选"),
       ]),
)

route(
    "/photos/user/{id}", "get",
    op("图寻题目", "我的投稿详情", "getMyPhotoDetail",
       security="auth", ok="UserPhotoDetail",
       description="仅 pending / rejected 状态的投稿可查看详情；其他状态返回 404。",
       params=[p("id", s_int64(minimum=1), "题目 ID")],
       errors=(400, 401, 403, 404)),
)

route(
    "/photos/{id}", "get",
    op("图寻题目", "题目详情", "getPhotoDetail",
       security="optional", ok="PhotoDetail",
       params=[p("id", s_int64(minimum=1), "题目 ID")],
       errors=(400, 404)),
)

route(
    "/photos/{id}/comments", "get",
    op("图寻题目", "题目评论列表", "listPhotoComments",
       security="optional", ok="CommentItemPage",
       params=[p("id", s_int64(minimum=1), "题目 ID")] + PAGE + [
           q("sort_by", s_str(enum=["created_at", "likes_count"]), "排序方式"),
       ],
       errors=(400, 404)),
)

route(
    "/photos/{id}/comments", "post",
    op("图寻题目", "发表评论", "createPhotoComment",
       security="auth", ok="ResponseIS", ok_status=201, ok_desc="评论成功，进入待审核",
       params=[p("id", s_int64(minimum=1), "题目 ID")],
       body=json_body(s_obj(
           {"content": s_str(minLength=1, maxLength=140, description="评论正文，1~140 字符")},
           required=["content"])),
       errors=(400, 401, 403, 404)),
)

route(
    "/photos/{id}/attempts", "post",
    op("图寻题目", "提交作答", "submitAttempt",
       security="auth", ok="ResponseIS", ok_status=201, ok_desc="提交成功，作答进入待审核",
       params=[p("id", s_int64(minimum=1), "题目 ID")],
       body=form_body(
           {
               "image_file": s_bin(description="现场拍摄图片文件"),
               "longitude": s_num(description="猜测点经度"),
               "latitude": s_num(description="猜测点纬度"),
               "coord_type": s_str(enum=COORD, description="坐标系类型"),
           },
           required=["image_file", "longitude", "latitude", "coord_type"],
       ),
       errors=(400, 401, 403, 404)),
)

route(
    "/photos/{id}/attempts/user", "get",
    op("图寻题目", "我对该题目的作答记录", "listMyPhotoAttempts",
       security="auth", ok="AttemptRecordPage",
       description="返回当前登录用户在该题目下的全部作答记录，本接口不接受分页参数。",
       params=[p("id", s_int64(minimum=1), "题目 ID")],
       errors=(400, 401, 403, 404)),
)

route(
    "/photos/{id}/solves", "get",
    op("图寻题目", "题目破解记录", "listPhotoSolves",
       security="optional", ok="SolveItemPage",
       description="仅返回已判定为 solved 的作答记录。",
       params=[p("id", s_int64(minimum=1), "题目 ID")] + PAGE,
       errors=(400, 404)),
)

route(
    "/photos/{id}/like", "put",
    op("图寻题目", "切换题目点赞", "togglePhotoLike",
       security="auth", ok="LikeResult",
       description="幂等切换：已点赞则取消，未点赞则点赞。",
       params=[p("id", s_int64(minimum=1), "题目 ID")],
       errors=(400, 401, 403, 404)),
)

# ---------------------------- 作答 ----------------------------
route(
    "/attempts/user", "get",
    op("作答", "我的作答记录", "listMyAttempts",
       security="auth", ok="UserAttemptCardPage",
       params=PAGE + [
           q("activity_id", s_int64(), "按活动筛选"),
           q("status", s_str(enum=ATTEMPT_STATUS), "按作答状态筛选"),
       ]),
)

# ---------------------------- 点赞 ----------------------------
route(
    "/solves/{id}/like", "put",
    op("点赞", "切换破解记录点赞", "toggleSolveLike",
       security="auth", ok="LikeResult",
       description="幂等切换破解记录（作答记录）的点赞状态。",
       params=[p("id", s_int64(minimum=1), "破解记录（作答）ID")],
       errors=(400, 401, 403, 404)),
)

# ---------------------------- 评论 ----------------------------
route(
    "/comments/{id}", "delete",
    op("评论", "删除评论", "deleteComment",
       security="auth", ok="ResponseIS",
       description="评论作者本人或管理员（水平 ≥ 2）可删除。",
       params=[p("id", s_int64(minimum=1), "评论 ID")],
       errors=(400, 401, 403, 404)),
)

route(
    "/comments/{id}/like", "put",
    op("评论", "切换评论点赞", "toggleCommentLike",
       security="auth", ok="LikeResult",
       description="幂等切换评论点赞状态。",
       params=[p("id", s_int64(minimum=1), "评论 ID")],
       errors=(400, 401, 403, 404)),
)

# ---------------------------- 积分 ----------------------------
route(
    "/score/logs", "get",
    op("积分", "我的积分流水", "listMyScoreLogs",
       security="auth", ok="ScoreLogPage", params=PAGE),
)

# ---------------------------- 奖品 ----------------------------
route(
    "/goods", "get",
    op("奖品", "上架奖品列表", "listGoods",
       security="public", ok="GoodItemPage",
       params=PAGE + [q_keyword()],
       errors=(400,)),
)

# ---------------------------- 兑换 ----------------------------
route(
    "/exchange", "get",
    op("兑换", "我的兑换记录", "listMyExchanges",
       security="auth", ok="ExchangeItemPage",
       params=PAGE + [
           q("status", s_str(enum=EXCHANGE_STATUS), "按兑换状态筛选"),
       ]),
)

route(
    "/exchange", "post",
    op("兑换", "兑换奖品", "claimExchange",
       security="auth", ok="ResponseIS", ok_status=201, ok_desc="兑换成功，返回核销码",
       description="扣减积分与库存并生成核销码。请求头 `Idempotency-Key` 用于防止重复兑换。",
       params=[{
           "name": "Idempotency-Key",
           "in": "header",
           "required": False,
           "schema": s_str(),
           "description": "幂等键。相同键的重复请求返回同一结果，避免重复扣分。",
       }],
       body=json_body(s_obj(
           {
               "good_id": s_int64(description="奖品 ID。业务必填，但 binding 未声明 required，"
                                              "缺失时服务端按 400 处理。"),
               "quantity": s_int32(minimum=1, description="兑换数量，至少 1"),
           },
           required=["quantity"])),
       errors=(400, 401, 403, 404, 409)),
)

# ---------------------------- 通知公告 ----------------------------
route(
    "/announcements", "get",
    op("通知公告", "通知列表", "listAnnouncements",
       security="auth", ok="AnnouncementPage",
       params=PAGE + [q_keyword()]),
)

route(
    "/announcements/{id}", "get",
    op("通知公告", "通知详情", "getAnnouncementDetail",
       security="auth", ok="AnnouncementDetail",
       description="读取本接口会将该通知标记为已读。",
       params=[p("id", s_int64(minimum=1), "通知 ID")],
       errors=(400, 401, 403, 404)),
)

# ---------------------------- 互动消息 ----------------------------
route(
    "/notifications", "get",
    op("互动消息", "互动消息列表", "listInteractionMessages",
       security="auth", ok="InteractionMessagePage",
       params=PAGE + [
           q("type", s_str(enum=["like", "comment"]), "按互动类型筛选"),
       ]),
)

route(
    "/notifications/read-all", "put",
    op("互动消息", "全部标记为已读", "markAllInteractionMessagesRead",
       security="auth", ok=None),
)

route(
    "/notifications/{id}/read", "put",
    op("互动消息", "标记单条为已读", "markInteractionMessageRead",
       security="auth", ok=None,
       params=[p("id", s_int64(minimum=1), "互动消息 ID")],
       errors=(400, 401, 403, 404)),
)

# ---------------------------- 反馈 ----------------------------
route(
    "/feedback", "post",
    op("反馈", "提交反馈", "createFeedback",
       security="auth", ok="ResponseIS", ok_status=201, ok_desc="提交成功",
       body=form_body(
           {
               "title": s_str(maxLength=20, description="反馈标题，最长 20 字符"),
               "content": s_str(minLength=1, maxLength=500, description="反馈正文，1~500 字符"),
               "type": s_int32(enum=[1, 2, 3, 4], description="反馈类型"),
               "phone": s_str(maxLength=20, description="联系电话，选填"),
               "media_file": s_bin(description="附件文件，选填"),
           },
           required=["title", "content", "type"],
       ),
       errors=(400, 401, 403)),
)

# ---------------------------- 内容位 ----------------------------
route(
    "/contents/{key}", "get",
    op("内容位", "按 key 获取内容位", "getContentBlock",
       security="public", ok="ContentBlock",
       params=[p("key", s_str(), "内容位标识")],
       errors=(400, 404)),
)

# ---------------------------- 运维 ----------------------------
route(
    "/box", "get",
    op("运维", "查询自动审批状态", "getAutoApproveStatus",
       security="auth", ok="string",
       description="返回当前 AUTO_APPROVAL 配置的人话描述。"),
)

# ---------------------------- 管理端 ----------------------------
route(
    "/admin/photos", "get",
    op("管理端", "题目池列表", "adminListPhotos",
       security="auth", ok="AdminPhotoListPage",
       params=PAGE + [
           q("status", s_str(enum=PHOTO_STATUS), "按审核状态筛选"),
           q("activity_ids", s_arr(s_int64()),
             "按活动 ID 多选筛选。服务端以 `activity_ids[N]=值` 的数组下标形式解析，"
             "可用 `activity_ids[0]=1&activity_ids[1]=2` 传多个。"),
           q("solved", s_bool(), "true 只看已破解，false 只看未破解"),
           q_keyword(),
           q_user_keyword(),
       ]),
)

route(
    "/admin/photos", "post",
    op("管理端", "管理员新增题目", "adminCreatePhoto",
       security="auth", ok="ResponseIS", ok_status=201, ok_desc="创建成功",
       body=form_body(
           {
               "activity_id": s_int64(description="所属活动 ID"),
               "title": s_str(maxLength=20, description="题目标题，最长 20 字符"),
               "description": s_str(maxLength=50, description="题目描述，最长 50 字符"),
               "image_file": s_bin(description="题目图片文件"),
               "longitude": s_num(description="拍摄点经度"),
               "latitude": s_num(description="拍摄点纬度"),
               "coord_type": s_str(enum=COORD, description="坐标系类型"),
           },
           required=["activity_id", "title", "image_file", "longitude", "latitude", "coord_type"],
       ),
       errors=(400, 401, 403, 404)),
)

route(
    "/admin/photos/{id}", "put",
    op("管理端", "管理员编辑题目", "adminUpdatePhoto",
       security="auth", ok="ResponseIS",
       description="multipart/form-data，所有字段选填，仅提交需要变更的字段。",
       params=[p("id", s_int64(minimum=1), "题目 ID")],
       body=form_body({
           "title": s_str(maxLength=20, description="题目标题，最长 20 字符"),
           "description": s_str(maxLength=50, description="题目描述，最长 50 字符"),
           "image_file": s_bin(description="替换用题目图片文件"),
           "longitude": s_num(description="拍摄点经度"),
           "latitude": s_num(description="拍摄点纬度"),
           "coord_type": s_str(enum=COORD, description="坐标系类型"),
       }),
       errors=(400, 401, 403, 404)),
)

route(
    "/admin/photos/{id}/review", "put",
    op("管理端", "审核题目", "adminReviewPhoto",
       security="auth", ok="ResponseIS",
       params=[p("id", s_int64(minimum=1), "题目 ID")],
       body=json_body(s_obj(
           {
               "action": s_str(enum=["approve", "reject"], description="审核动作"),
               "reject_reason": s_str(maxLength=50, description="驳回原因，action=reject 时应填写"),
           },
           required=["action"])),
       errors=(400, 401, 403, 404, 409)),
)

route(
    "/admin/attempts", "get",
    op("管理端", "作答列表", "adminListAttempts",
       security="auth", ok="AdminAttemptListPage",
       params=PAGE + [
           q("status", s_str(enum=ATTEMPT_STATUS), "按作答状态筛选"),
           q_keyword(),
           q("photo_keyword", s_str(maxLength=50), "按题目标题模糊搜索"),
           q_user_keyword(),
       ]),
)

route(
    "/admin/attempts/{id}/review", "put",
    op("管理端", "审核作答", "adminReviewAttempt",
       security="auth", ok="ResponseIS",
       description="判定作答是否破解成功；solved 时按活动配置的阶梯规则发放积分。",
       params=[p("id", s_int64(minimum=1), "作答 ID")],
       body=json_body(s_obj(
           {
               "solved": s_str(enum=["solved", "unsolved"], description="判定结果"),
               "reject_reason": s_str(maxLength=50, description="驳回原因，unsolved 时应填写"),
           },
           required=["solved"])),
       errors=(400, 401, 403, 404, 409)),
)

route(
    "/admin/comments", "get",
    op("管理端", "评论列表", "adminListComments",
       security="auth", ok="AdminCommentListPage",
       params=PAGE + [
           q("status", s_str(enum=PHOTO_STATUS), "按审核状态筛选"),
           q_keyword(),
           q("photo_keyword", s_str(maxLength=50), "按题目标题模糊搜索"),
           q_user_keyword(),
       ]),
)

route(
    "/admin/comments/{id}/review", "put",
    op("管理端", "审核评论", "adminReviewComment",
       security="auth", ok="ResponseIS",
       params=[p("id", s_int64(minimum=1), "评论 ID")],
       body=json_body(s_obj(
           {
               "action": s_str(enum=["approve", "reject"], description="审核动作"),
               "reject_reason": s_str(maxLength=50, description="驳回原因，action=reject 时应填写"),
           },
           required=["action"])),
       errors=(400, 401, 403, 404, 409)),
)

route(
    "/admin/activity", "get",
    op("管理端", "活动列表", "adminListActivities",
       security="auth", ok="ActivityCardPage",
       params=PAGE + [
           q_keyword(),
           q("status", s_str(enum=ACTIVITY_STATUS_ADMIN), "按活动状态筛选"),
       ]),
)

route(
    "/admin/activity", "post",
    op("管理端", "创建活动", "adminCreateActivity",
       security="auth", ok="ResponseIS", ok_status=201, ok_desc="创建成功",
       body=form_body(
           {
               "title": s_str(maxLength=20, description="活动标题，最长 20 字符"),
               "cover_file": s_bin(description="活动封面图片文件"),
               "description": s_str(maxLength=100, description="活动描述，最长 100 字符"),
               "start_time": s_dt(description="开始时间，RFC3339 字符串"),
               "end_time": s_dt(description="结束时间，RFC3339 字符串"),
               "reward_tiers": s_str(
                   description='答题奖励阶梯的 JSON 字符串，形如 '
                               '[{"batch":1,"rank_limit":3,"attempt_points":20},...]，'
                               'rank_limit 为 -1 表示不限名次'),
               "photo_points": s_int32(minimum=0, description="上传图片过审奖励积分，默认 5"),
           },
           required=["title", "cover_file", "description", "start_time", "end_time"],
       ),
       errors=(400, 401, 403)),
)

route(
    "/admin/activity/{id}", "put",
    op("管理端", "更新活动", "adminUpdateActivity",
       security="auth", ok="ResponseIS",
       description="multipart/form-data，所有字段选填。",
       params=[p("id", s_int64(minimum=1), "活动 ID")],
       body=form_body({
           "title": s_str(maxLength=20, description="活动标题，最长 20 字符"),
           "cover_file": s_bin(description="替换用活动封面图片文件"),
           "description": s_str(maxLength=100, description="活动描述，最长 100 字符"),
           "start_time": s_dt(description="开始时间，RFC3339 字符串"),
           "end_time": s_dt(description="结束时间，RFC3339 字符串"),
           "reward_tiers": s_str(description="答题奖励阶梯的 JSON 字符串"),
           "photo_points": s_int32(minimum=0, description="上传图片过审奖励积分"),
       }),
       errors=(400, 401, 403, 404)),
)

route(
    "/admin/activity/{id}", "delete",
    op("管理端", "删除活动", "adminDeleteActivity",
       security="auth", ok="ResponseIS",
       params=[p("id", s_int64(minimum=1), "活动 ID")],
       errors=(400, 401, 403, 404, 409)),
)

route(
    "/admin/goods", "get",
    op("管理端", "奖品列表", "adminListGoods",
       security="auth", ok="GoodItemPage",
       params=PAGE + [
           q("status", s_str(enum=["in_store", "out_store"]), "按上架状态筛选"),
           q_keyword(),
       ]),
)

route(
    "/admin/goods", "post",
    op("管理端", "创建奖品", "adminCreateGood",
       security="auth", ok="ResponseIS", ok_status=201, ok_desc="创建成功",
       body=form_body(
           {
               "name": s_str(maxLength=20, description="奖品名称，最长 20 字符"),
               "description": s_str(maxLength=50, description="奖品描述，最长 50 字符"),
               "score_price": s_int32(minimum=0, description="兑换所需积分"),
               "stock": s_int32(minimum=0, description="库存数量"),
               "image_file": s_bin(description="奖品图片文件"),
               "status": s_str(enum=["in_store", "out_store"], description="上架状态"),
           },
           required=["name", "score_price", "stock", "image_file"],
       ),
       errors=(400, 401, 403)),
)

route(
    "/admin/goods/{id}", "put",
    op("管理端", "更新奖品", "adminUpdateGood",
       security="auth", ok="ResponseIS",
       description="multipart/form-data，所有字段选填。",
       params=[p("id", s_int64(minimum=1), "奖品 ID")],
       body=form_body({
           "name": s_str(maxLength=20, description="奖品名称，最长 20 字符"),
           "description": s_str(maxLength=50, description="奖品描述，最长 50 字符"),
           "score_price": s_int32(minimum=0, description="兑换所需积分"),
           "stock": s_int32(minimum=0, description="库存数量"),
           "image_file": s_bin(description="替换用奖品图片文件"),
           "status": s_str(enum=["in_store", "out_store"], description="上架状态"),
       }),
       errors=(400, 401, 403, 404)),
)

route(
    "/admin/goods/{id}", "delete",
    op("管理端", "删除奖品", "adminDeleteGood",
       security="auth", ok=None,
       description="已产生兑换记录的奖品不允许删除，将返回冲突错误。",
       params=[p("id", s_int64(minimum=1), "奖品 ID")],
       errors=(400, 401, 403, 404, 409)),
)

route(
    "/admin/exchange", "get",
    op("管理端", "兑换记录列表", "adminListExchanges",
       security="auth", ok="AdminExchangePage",
       params=PAGE + [
           q("status", s_str(enum=EXCHANGE_STATUS), "按兑换状态筛选"),
           q_keyword(),
           q("verify_code", s_str(), "按核销码精确查询"),
           q_user_keyword(),
           q("good_keyword", s_str(maxLength=50), "按奖品名称模糊搜索"),
       ]),
)

route(
    "/admin/exchange/{id}/verify", "put",
    op("管理端", "核销或取消兑换", "adminVerifyExchange",
       security="auth", ok=None,
       description="action=verify 核销并记录核销时间；action=cancel 取消并退还积分与库存。",
       params=[p("id", s_int64(minimum=1), "兑换记录 ID")],
       body=json_body(s_obj(
           {"action": s_str(enum=["verify", "cancel"], description="核销动作")},
           required=["action"])),
       errors=(400, 401, 403, 404, 409)),
)

route(
    "/admin/feedback", "get",
    op("管理端", "反馈列表", "adminListFeedback",
       security="auth", ok="FeedbackPage",
       params=PAGE + [
           q("type", s_int32(enum=[1, 2, 3, 4]), "按反馈类型筛选"),
           q("status", s_str(enum=["pending", "resolved"]), "按处理状态筛选"),
           q_keyword(),
           q_user_keyword(),
       ]),
)

route(
    "/admin/feedback/{id}", "get",
    op("管理端", "反馈详情", "adminGetFeedbackDetail",
       security="auth", ok="FeedbackDetail",
       params=[p("id", s_int64(minimum=1), "反馈 ID")],
       errors=(400, 401, 403, 404)),
)

route(
    "/admin/feedback/{id}", "put",
    op("管理端", "处理反馈", "adminReviewFeedback",
       security="auth", ok=None,
       params=[p("id", s_int64(minimum=1), "反馈 ID")],
       body=json_body(s_obj(
           {"status": s_str(enum=["pending", "resolved"], description="目标处理状态")},
           required=["status"])),
       errors=(400, 401, 403, 404)),
)

route(
    "/admin/announcements", "get",
    op("管理端", "通知列表（含已读人数）", "adminListAnnouncements",
       security="auth", ok="AdminAnnouncementPage",
       params=PAGE + [q_keyword()]),
)

route(
    "/admin/announcements", "post",
    op("管理端", "发布通知", "adminCreateAnnouncement",
       security="auth", ok="ResponseIS", ok_status=201, ok_desc="发布成功",
       body=form_body(
           {
               "title": s_str(maxLength=20, description="通知标题，最长 20 字符"),
               "content": s_str(maxLength=10000, description="通知正文，最长 10000 字符"),
               "image_file": s_bin(description="配图文件，选填"),
               "related_type": s_str(enum=["activity"], description="关联业务类型，选填"),
               "related_id": s_int64(description="关联业务对象 ID，选填"),
           },
           required=["title", "content"],
       ),
       errors=(400, 401, 403)),
)

route(
    "/admin/announcements/{id}", "get",
    op("管理端", "通知详情", "adminGetAnnouncementDetail",
       security="auth", ok="AdminAnnouncementDetail",
       description="管理端读取，不改变已读状态。",
       params=[p("id", s_int64(minimum=1), "通知 ID")],
       errors=(400, 401, 403, 404)),
)

route(
    "/admin/announcements/{id}", "put",
    op("管理端", "更新通知", "adminUpdateAnnouncement",
       security="auth", ok="ResponseIS",
       description="multipart/form-data，所有字段选填。",
       params=[p("id", s_int64(minimum=1), "通知 ID")],
       body=form_body({
           "title": s_str(maxLength=20, description="通知标题，最长 20 字符"),
           "content": s_str(maxLength=10000, description="通知正文，最长 10000 字符"),
           "image_file": s_bin(description="替换用配图文件"),
           "remove_image": s_bool(description="置 true 移除已有配图"),
           "remove_relation": s_bool(description="置 true 解除已有业务关联"),
           "related_type": s_str(enum=["activity"], description="关联业务类型"),
           "related_id": s_int64(description="关联业务对象 ID"),
       }),
       errors=(400, 401, 403, 404)),
)

route(
    "/admin/announcements/{id}", "delete",
    op("管理端", "删除通知", "adminDeleteAnnouncement",
       security="auth", ok=None,
       params=[p("id", s_int64(minimum=1), "通知 ID")],
       errors=(400, 401, 403, 404)),
)

route(
    "/admin/contents/{key}", "put",
    op("管理端", "更新内容位", "adminUpdateContentBlock",
       security="auth", ok=None,
       params=[p("key", s_str(), "内容位标识")],
       body=json_body(s_obj(
           {
               "content": s_str(maxLength=10000, description="内容正文，最长 10000 字符"),
               "related_id": s_int64(description="关联业务对象 ID，选填"),
           },
           required=["content"])),
       errors=(400, 401, 403, 404)),
)

route(
    "/admin/stats", "get",
    op("管理端", "工作台统计", "adminGetStats",
       security="auth", ok="AdminStats"),
)

route(
    "/admin/users", "get",
    op("管理端", "用户列表（仅 Level 3）", "adminListUsers",
       security="auth", ok="AdminUserPage",
       description="仅超级管理员（Level 3）可调用。用户治理接口不向普通管理员开放。",
       params=PAGE + [
           q_keyword(),
           q("status", s_str(enum=["active", "banned"]), "按账号状态筛选"),
           q("level", s_int32(enum=[1, 2, 3]), "按权限等级筛选"),
       ]),
)

route(
    "/admin/users/{id}/status", "put",
    op("管理端", "封禁/解封用户（仅 Level 3）", "adminSetUserStatus",
       security="auth", ok=None,
       description="仅超级管理员（Level 3）可调用，且不能作用于自身或其他 Level 3 账号。",
       params=[p("id", s_int64(minimum=1), "用户 ID")],
       body=json_body(s_obj(
           {"status": s_str(enum=["banned", "active"], description="目标账号状态")},
           required=["status"])),
       errors=(400, 401, 403, 404)),
)

route(
    "/admin/users/{id}/level", "put",
    op("管理端", "调整权限等级（仅 Level 3）", "adminUpdateUserLevel",
       security="auth", ok=None,
       description="仅超级管理员（Level 3）可调用，且只能在 Level 1 与 Level 2 之间调整。",
       params=[p("id", s_int64(minimum=1), "用户 ID")],
       body=json_body(s_obj(
           {"target_level": s_int32(enum=[1, 2], description="目标权限等级")},
           required=["target_level"])),
       errors=(400, 401, 403, 404)),
)

# ======================================================================
# 自检
# ======================================================================


def build():
    schemas = dict(SCHEMAS)
    # 补上 `string` 响应体（/box 返回纯字符串）
    schemas["string"] = s_str(description="自动审批状态描述")
    # 补上自动生成的信封 schema
    schemas.update(ENVELOPES)

    spec = {
        "openapi": "3.0.3",
        "info": {
            "title": "图寻 Tu-Xun API",
            "description": (
                "校园图片定位挑战平台后端接口。本文件由 `docs/gen_openapi.py` 依据 "
                "`router/router.go` 与 `service/struct.go` 生成，独立于仓库既有的 "
                "`apifox-import.json` / `api.md`，改动服务端后请重新运行该脚本。\n\n"
                "**统一响应信封**：除 `/auth/oauth/*` 返回 HTML 外，所有接口均返回 "
                "`{success, resp, message, code}`。成功时 `success=true`、`code=0`、"
                "`message=\"\"`；失败时 `success=false`、`resp=null`，`message` 形如 "
                "「参数错误: ...」，`code` 取自公共错误码表。\n\n"
                "**已停用的接口**：`GET /test/login` 在当前代码中被注释，实际返回 404；"
                "该条目标记为 `deprecated` 且带 `x-enabled: false`，其失败语义为 302 跳转"
                "而非 JSON 错误体，详见该条目说明。\n\n"
                "**公共错误码**：3 参数错误、4 系统错误、5 操作错误、6 鉴权错误、"
                "7 权限错误、8 冲突错误、9 频率限制。\n\n"
                "**HTTP 状态码映射**：3→400、5→400、6→401、7→403、8→409、9→429；"
                "4（系统错误）按现有中间件实现返回 HTTP 200，需以 `success`/`code` 判定成败，"
                "不可仅凭 HTTP 状态码判断。\n\n"
                "**鉴权**：`cookieAuth` 为 Cookie `tz-sessions`（Web/H5），"
                "`sessionIdAuth` 为请求头 `X-Session-Id`（小程序/跨域）。二者为 OR 关系，"
                "任一有效即可。标注 `security: []` 的为公开接口；对可选登录接口，"
                "额外允许匿名（`{}`），登录与否只影响 `liked`/`solved` 等个性化字段。\n\n"
                "**权限等级**：1 普通用户、2 管理员、3 超级管理员。`/admin/*` 需 Level ≥ 2，"
                "用户治理类接口需 Level 3。\n\n"
                "**媒体 URL**：所有媒体地址均由后端下发完整 URL，生产环境可能为有时效的私有"
                "对象存储签名 URL。客户端须将其视为不透明字符串，不得自行拼接、解析或长期持久化，"
                "失效后重新请求对应业务接口。\n\n"
                "**CORS**：服务端返回 `Access-Control-Expose-Headers: Date`，"
                "以便跨域前端读取服务器时间。"
            ),
            "version": "1.0.0",
            "contact": {"name": "Tu-Xun Backend Team",
                        "url": "https://github.com/zjy-141/tu-xun"},
        },
        "servers": [
            {"url": "/api", "description": "当前部署的同源 API"},
            {"url": "http://127.0.0.1:8088/api", "description": "本地开发"},
        ],
        "security": [{"cookieAuth": []}, {"sessionIdAuth": []}],
        "tags": [
            {"name": "测试", "description": "测试登录。当前路由在代码中已被注释，未启用"},
            {"name": "认证", "description": "小程序 web-view 统一认证跳板，返回 HTML 而非 JSON"},
            {"name": "用户", "description": "登录、登出、个人信息与头像"},
            {"name": "活动", "description": "活动卡片列表"},
            {"name": "图寻题目", "description": "题目浏览、投稿、评论、作答与点赞"},
            {"name": "作答", "description": "我的作答记录"},
            {"name": "点赞", "description": "破解记录点赞"},
            {"name": "评论", "description": "评论删除与点赞"},
            {"name": "积分", "description": "积分流水"},
            {"name": "奖品", "description": "上架奖品列表"},
            {"name": "兑换", "description": "奖品兑换与兑换记录"},
            {"name": "通知公告", "description": "通知列表与详情"},
            {"name": "互动消息", "description": "点赞/评论互动消息与已读标记"},
            {"name": "反馈", "description": "用户反馈提交"},
            {"name": "内容位", "description": "可运营内容位读取"},
            {"name": "运维", "description": "运维状态查询"},
            {"name": "管理端", "description": "审核、运营与用户治理（Level ≥ 2，用户治理需 Level 3）"},
        ],
        "paths": PATHS,
        "components": {
            "securitySchemes": {
                "cookieAuth": {
                    "type": "apiKey",
                    "in": "cookie",
                    "name": "tz-sessions",
                    "description": "Web/H5 端会话 Cookie。生产环境强制 HttpOnly、Secure、"
                                   "SameSite=Lax；有效期 14 天，剩余不足 7 天时随有效请求自动续期。",
                },
                "sessionIdAuth": {
                    "type": "apiKey",
                    "in": "header",
                    "name": "X-Session-Id",
                    "description": "小程序/跨域端凭据，取自登录响应体的 `session_id`。"
                                   "由请求头透传，不依赖 Cookie，天然免疫 CSRF。",
                },
            },
            "schemas": schemas,
        },
    }
    return spec


def validate(spec):
    """结构自检：$ref 可解析、operationId 唯一、每个 operation 有 responses。"""
    errors = []
    schemas = spec["components"]["schemas"]
    methods = ("get", "post", "put", "delete", "patch")
    seen = {}
    count = 0

    for path, item in spec["paths"].items():
        if not path.startswith("/"):
            errors.append("path 未以 / 开头: " + path)
        for method in methods:
            operation = item.get(method)
            if operation is None:
                continue
            count += 1
            label = method.upper() + " " + path
            opid = operation.get("operationId")
            if not opid:
                errors.append(label + " 缺少 operationId")
            elif opid in seen:
                errors.append("operationId 重复: " + opid + "（" + seen[opid] + " 与 " + label + "）")
            else:
                seen[opid] = label
            if not operation.get("responses"):
                errors.append(label + " 缺少 responses")
            if "security" not in operation:
                errors.append(label + " 缺少 security")
            if "tags" not in operation or not operation["tags"]:
                errors.append(label + " 缺少 tags")

    def walk(node, where):
        if isinstance(node, dict):
            r = node.get("$ref")
            if isinstance(r, str):
                if not r.startswith("#/components/schemas/"):
                    errors.append(where + " 存在非 components.schemas 的 $ref: " + r)
                elif r.rsplit("/", 1)[-1] not in schemas:
                    errors.append(where + " 的 $ref 无法解析: " + r)
            for value in node.values():
                walk(value, where)
        elif isinstance(node, list):
            for value in node:
                walk(value, where)

    walk(spec["paths"], "paths")
    walk(schemas, "components.schemas")

    # 未被引用的 schema 仅提示
    text = json.dumps(spec)
    warnings = [n for n in schemas if "#/components/schemas/" + n not in text]

    return count, errors, warnings


def main():
    spec = build()
    count, errors, warnings = validate(spec)
    if errors:
        for e in errors:
            print("[FAIL] " + e)
        print("validation failed: %d problem(s)" % len(errors))
        return 1
    OUT.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for w in sorted(warnings):
        print("[warn] unreferenced schema: " + w)
    size = OUT.stat().st_size
    print("OK: %s" % OUT)
    print("operations=%d paths=%d schemas=%d bytes=%d"
          % (count, len(spec["paths"]), len(spec["components"]["schemas"]), size))
    return 0


if __name__ == "__main__":
    sys.exit(main())
