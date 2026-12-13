// Replicant Card Rev D — By DanimanX. All distances in mm.
// Component coordinates x = KiCad x - 98.5, y = 177 - KiCad y.
// Local z increases from each outer surface to the mating plane.
$fn = 40;
w = 60.5;
lip = 39;
body = 79;
seam = 3.9;
rear = 5.8;
wall = 1.6;
pack = [68,50,7];
gap = 0.8;
tray = [pack.x+2*(wall+gap),pack.y+2*(wall+gap),pack.z+1.5+wall];
x0 = (w-tray.x)/2;
y0 = 64;
led_y = 60.7;
lug_r = 3.1;
frame_lugs = [[-2,45],[w+2,52.8],[7,81],[w-7,81]];
lid_lugs = [for(x=[-2,tray.x+2],y=[6,tray.y-6]) [x,y]];
assert(y0 > led_y+2 && y0+tray.y > body);
assert(min([for(p=frame_lugs) p.y-lug_r]) > lip);

module lugs(points,h) {
    for(p=points) translate([p.x,p.y,0]) cylinder(r=lug_r,h=h);
}
module holes(points,h,d,z=-0.1) {
    for(p=points) translate([p.x,p.y,z]) cylinder(d=d,h=h+0.2);
}

module frame(front) {
    depth = front ? seam : rear;
    z = depth-seam;
    difference() {
        union() {
            translate([0,0,z]) cube([w,body,seam]);
            if (!front) translate([0,lip+1,0]) cube([w,body-lip-1,z+0.1]);
            lugs(frame_lugs,depth);
        }
        // Narrow tongue under the Pocket lip. Leave 2.5 mm over the FPGA edge.
        // Recess the SOIC flash and microSD socket on the solder side.
        if (front) {
            translate([9,35,0.8]) cube([10,9,depth]);
            translate([1.25,60,1.25]) cube([15,15.5,depth]);
        }
        translate([1.25,12.75,z+wall]) cube([w-2.5,body-12.75-wall,depth]);
        if (!front) {
            translate([1.25,40,wall]) cube([w-2.5,body-40-wall,depth]);
            translate([17,35,z+0.9]) cube([26,6,depth]);
            for(x=[50.5,52.5])
                translate([x,led_y,-0.1]) cylinder(d=1.6,h=depth+1);
        }
        translate([3.5,-1,z+wall]) cube([w-7,14,seam]);
        // Cut ports relative to PCB centre. USB and reset are on the component side.
        translate([w-2,39.9,front ? depth-0.7 : depth-3.95])
            cube([4,10.6,5]);
        translate([w-2,56.7,depth+(front ? 1.25 : -1.25)])
            rotate([0,90,0]) cylinder(d=2.4,h=5);
        translate([-2,60.7,front ? depth-2.8 : depth-0.65]) cube([4,14.6,4]);
        if (front) {
            translate([0,68,-0.1]) cylinder(r=4,h=depth+1);
            for(t=[["REPLICANT CARD",64,4.3],["By DanimanX",56.5,3.2]])
                translate([w/2,t[1],-0.01]) mirror([1,0,0])
                    linear_extrude(0.55) text(t[0],size=t[2],halign="center",font="Liberation Sans:style=Bold");
        }
        holes(frame_lugs,depth,front ? 2.4 : 1.7);
    }
    // Opposing locating ledges capture the 1 mm board with 0.15 mm total play.
    for (x=[1.2,w-2.2],y=[16,31])
        translate([x,y,z+wall-0.1]) cube([1,5,seam-wall-0.575+0.1]);
}

module tray_part(lid) {
    h = lid ? wall : tray.z;
    difference() {
        union() {
            cube([tray.x,tray.y,h]);
            lugs(lid_lugs,h);
        }
        if (!lid) translate([wall,wall,-0.1])
            cube([pack.x+2*gap,pack.y+2*gap,h-wall+0.1]);
        holes(lid_lugs,lid ? h : 7, lid ? 2.4 : 1.7);
    }
}

module back() {
    difference() {
        union() {
            translate([0,0,tray.z-0.1]) frame(false);
            translate([x0,y0,0]) tray_part(false);
        }
        // Insulated cable passage beside the SDRAM, opposite J4.
        translate([54.5,66,tray.z-wall-0.1]) cube([3.6,7,2*wall+0.2]);
    }
}

// Exterior down. Support the back frame and bridge above the open tray.
translate([6,0,0]) frame(true);
translate([w*2+42,0,0]) mirror([1,0,0]) back();
translate([6,90,0]) tray_part(true);
