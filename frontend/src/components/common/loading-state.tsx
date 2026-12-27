import { Loader2 } from "lucide-react";

import { Card, CardContent } from "@/components/ui/card";

interface LoadingStateProps {
  message?: string;
}

export function LoadingState({ message = "Loading..." }: LoadingStateProps) {
  return (
    <div className="flex min-h-[240px] items-center justify-center p-6">
      <Card className="w-full max-w-md">
        <CardContent className="flex items-center justify-center gap-3 py-8">
          <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
          <span className="text-sm text-muted-foreground">{message}</span>
        </CardContent>
      </Card>
    </div>
  );
}