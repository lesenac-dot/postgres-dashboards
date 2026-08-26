from __future__ import annotations
import contextlib
from rich.text import Text
from textual.widgets import Static
import plotext as plt

class Graph(Static):
    DEFAULT_CSS = "Graph { height: 12; background: #0a0e1b; border: solid #384c7a; padding: 0; }"
    def __init__(self,label,color=(68,180,255),unit="",**kwargs):
        super().__init__("",**kwargs);self.label=label;self.color=color;self.unit=unit;self.values=[]
    def on_resize(self):self.draw_graph()
    def update_data(self,values):self.values=[float(v or 0) for v in values];self.draw_graph()
    def draw_graph(self):
        if not self.values:self.update(Text(f"  {self.label}\n  collecting history...",style="dim"));return
        w,h=self.size.width,self.size.height
        if w<12 or h<5:return
        try:
            plt.clf();plt.canvas_color((10,14,27));plt.axes_color((10,14,27));plt.ticks_color((133,159,213));plt.plotsize(w,h)
            y=self.values[-max(1,w):];plt.plot(list(range(len(y))),y,marker="braille",label=self.label,color=self.color)
            low,high=min(y),max(y);pad=(high-low)*.05 if high!=low else abs(high)*.1 or 1
            low=max(0,low-pad) if min(y)>=0 else low-pad;high+=pad;span=high-low
            ticks=[low+i*span/4 for i in range(5)];dec=0 if span>=100 else 1 if span>=10 else 2
            with contextlib.suppress(Exception):plt.ylim(low,high)
            plt.yticks(ticks,[f"{v:.{dec}f}{self.unit}" for v in ticks]);plt.xticks([])
            self.update(Text.from_ansi(plt.build()))
        except Exception:pass

def pct_bar(pct,width=14):
    pct=min(max(float(pct or 0),0),100);filled=int(pct/100*width);color="green" if pct<70 else "yellow" if pct<85 else "red"
    return Text("█"*filled+"░"*(width-filled)+f" {pct:5.1f}%",style=color)
