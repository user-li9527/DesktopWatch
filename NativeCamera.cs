using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Collections.Generic;
using Windows.Foundation;
using Windows.Devices.Enumeration;
using Windows.Media.Capture;
using Windows.Media.Capture.Frames;
using Windows.Media.MediaProperties;
using Windows.Graphics.Imaging;
using Windows.Storage.Streams;

class NativeCamera {
 static T Wait<T>(IAsyncOperation<T> op) {
    var timer=System.Diagnostics.Stopwatch.StartNew();
    while(op.Status==AsyncStatus.Started){if(timer.ElapsedMilliseconds>7000){op.Cancel();throw new TimeoutException("operation timed out");}System.Windows.Forms.Application.DoEvents();Thread.Sleep(10);}
    return op.GetResults();
 }
 static void Wait(IAsyncAction op) {
    var timer=System.Diagnostics.Stopwatch.StartNew();
    while(op.Status==AsyncStatus.Started){if(timer.ElapsedMilliseconds>7000){op.Cancel();throw new TimeoutException("camera initialization timed out");}System.Windows.Forms.Application.DoEvents();Thread.Sleep(10);}
    op.GetResults();
 }
 [STAThread] static int Main(string[] args){
 string stage="enumerate";string policy="Unknown";
 try{
    var devices=Wait(DeviceInformation.FindAllAsync(DeviceClass.VideoCapture)).ToArray();
    if(args.Length==0 || args[0]=="list"){
       Console.OutputEncoding=new UTF8Encoding(false);
       foreach(var d in devices) Console.WriteLine(d.Name.Replace("\n"," ").Replace("\r"," "));
       return 0;
    }
    var device=devices[int.Parse(args[1])];
    try{policy=DeviceAccessInformation.CreateFromId(device.Id).CurrentStatus.ToString();}catch{}
    if(args[0]=="access"){Console.WriteLine(policy);return 0;}
    stage="initialize"; using(var media=new MediaCapture()){
       var settings=new MediaCaptureInitializationSettings{
          VideoDeviceId=device.Id, StreamingCaptureMode=StreamingCaptureMode.Video, MemoryPreference=MediaCaptureMemoryPreference.Cpu,
          SharingMode=args.Length>2 && args[2]=="exclusive"?MediaCaptureSharingMode.ExclusiveControl:MediaCaptureSharingMode.SharedReadOnly
       };
       Wait(media.InitializeAsync(settings));
       stage="select color stream"; var source=media.FrameSources.Values.Where(s=>s.Info.SourceKind==MediaFrameSourceKind.Color)
           .OrderByDescending(s=>s.Info.MediaStreamType==MediaStreamType.VideoPreview).FirstOrDefault();
       if(source==null)throw new Exception("No color stream");
       stage="create reader"; using(var reader=Wait(media.CreateFrameReaderAsync(source,MediaEncodingSubtypes.Bgra8))){
           stage="start reader"; var state=Wait(reader.StartAsync());if(state!=MediaFrameReaderStartStatus.Success)throw new Exception("Start: "+state);
           stage="read frame"; using(var output=new BinaryWriter(Console.OpenStandardOutput())){
               var gap=System.Diagnostics.Stopwatch.StartNew();
               while(gap.ElapsedMilliseconds<5000){
                   using(var frame=reader.TryAcquireLatestFrame()){
                      if(frame==null){Thread.Sleep(20);continue;}
                      using(var bmp=frame.VideoMediaFrame.SoftwareBitmap){
                         if(bmp==null)continue;
                         int n=checked(bmp.PixelWidth*bmp.PixelHeight*4);
                         if(args[0]=="probe"){Console.WriteLine("OK "+bmp.PixelWidth+"x"+bmp.PixelHeight+" "+bmp.BitmapPixelFormat);return 0;}
                         var buf=new Windows.Storage.Streams.Buffer((uint)n);bmp.CopyToBuffer(buf);
                         byte[] bytes=new byte[n];using(var r=DataReader.FromBuffer(buf)){r.ReadBytes(bytes);}
                         output.Write(bmp.PixelWidth);output.Write(bmp.PixelHeight);output.Write(bytes);output.Flush();gap.Restart();
                      }
                   }
                   Thread.Sleep(70);
               }
               throw new TimeoutException("no frames");
           }
       }
    }
 }catch(Exception ex){Console.Error.WriteLine("0x"+ex.HResult.ToString("X8")+" "+stage+" / "+policy+" "+ex.Message);return 1;}
 }
}
