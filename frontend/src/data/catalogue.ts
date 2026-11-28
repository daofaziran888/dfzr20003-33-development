/** 图录缺证办理与付印回执的数据契约。 */

export type CataloguePage = {
  版面号: string
  作品ID: number | null
  作品名称: string
  认证ID: number | null
  证书状态: string
  版面状态: string
  认证标签: string
  认证类型?: string
}

export type CatalogueTask = {
  任务号: string
  类型: string
  提交人: string
  状态: string
  说明: string
  关联版面: string[]
  提交日期: string
  办理日期?: string
  封样取用回执?: string
  出版物ID?: number
  出版物名称?: string
}

export type Verification = {
  回执号: string
  版面情况: string
  图录完整性: string
  实收版面: string[]
  回执版面: string[]
  缺页: string[]
  多页: string[]
  未覆盖版面: string[]
  冒用证书: { 版面号: string; 冒用标签: string; 实际证书状态: string }[]
  需补印: boolean
  需另行开回执: boolean
  结论: string
  核对日期: string
}

export type PrintReceipt = {
  回执号: string
  出版物ID: number
  出版物名称: string
  用途: string
  版面列表: {
    版面号: string
    作品名称: string
    证书状态: string
    认证标签: string
    认证标签取值: string
    版面状态: string
  }[]
  版面情况: string
  图录全部版面: string[]
  提交人: string
  提交日期: string
  备注: string
  已留档: boolean
  核验记录: Verification[]
  最近核验: Verification | null
}

export type CatalogueSummary = {
  出版物ID: number
  出版物名称: string
  出版日期: string
  图录状态: string
  缺证异常: boolean
  缺证数量: number
  缺证版面: string[]
  图录版面: CataloguePage[]
  图录任务: CatalogueTask[]
  待办任务: CatalogueTask[]
  付印回执: PrintReceipt[]
  是否需补印: boolean
}

export type ReprintStatus = {
  出版物ID: number
  出版物名称: string
  回执数: number
  待核对回执: string[]
  需补印回执: string[]
  缺页: string[]
  冒用证书版面: string[]
  仍待核版面: string[]
  是否需补印: boolean
}
