import { InfoIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";

export function AboutDialog() {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button type="button" variant="outline" size="icon">
          <InfoIcon aria-hidden="true" data-icon="inline-start" />
          <span className="sr-only">关于</span>
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>TokenUsageView {__APP_VERSION__}</DialogTitle>
          <div className="leading-relaxed prose prose-neutral prose-sm dark:prose-invert [&_p]:my-2">
            <p>此页面展示了从本地Agent客户端（本站统称为Harness）统计而来的Token使用数据，用于展示和分析。Token价值为根据模型官方的刊列价计算得来，是一个偏高的数值，仅供参考。</p>
            <p>为了与国际惯例接轨，此页面采用英语的<a href="https://baike.baidu.com/item/%E8%AE%A1%E6%95%B0%E5%8D%95%E4%BD%8D/9836030" target="_blank">计数单位</a>缩写 K、M、B、T，分别对应中文计数单位千、百万、十亿、万亿。请注意这里的缩写并非<a href="https://baike.baidu.com/item/%E5%9B%BD%E9%99%85%E5%8D%95%E4%BD%8D%E5%88%B6%E8%AF%8D%E5%A4%B4/4172502" target="_blank">国际单位制词头</a>。</p>
            <p>每日（大概）05:00更新。</p>
          </div>
        </DialogHeader>
      </DialogContent>
    </Dialog>
  );
}
