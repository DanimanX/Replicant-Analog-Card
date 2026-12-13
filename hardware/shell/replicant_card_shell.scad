// Replicant Card Rev D — By DanimanX. Low-profile 505068 enclosure, mm.
// x = KiCad x - 98.5, y = 177 - KiCad y. Local frame z points inward.
$fn = 32;
w = 60.5;
lip = 39;
body = 79;
seam = 3.9;
rear = 6.8;
wall = 1.6;
pack = [68,50,5];
gap = 0.8;
tray = [pack.x+13.6,pack.y+2*(wall+gap),pack.z+1.5+wall];
x0 = (w-tray.x)/2;
y0 = lip+1.5;
top = y0+tray.y;
frame_screws = [[-2,46],[w+2,53.5],[7,84],[w-7,84]];
lid_screws = [for(x=[3,tray.x-3],y=[8.5,tray.y-8.5]) [x,y]];
assert(tray.z >= 8 && top >= 94);
assert(y0>lip && y0+wall < 55 && top>90);
assert((tray.x-pack.x)/2-gap-3 > 1.2);

// Flat-sided octagon, with an optional bevel at its upper face.
module panel(a,b,h,c,bevel=0) {
    module outline(inset,z) {
        translate([0,0,z]) linear_extrude(0.02)
            offset(delta=-inset) polygon([[0,c],[c,0],[a-c,0],[a,c],
                [a,b-c],[a-c,b],[c,b],[0,b-c]]);
    }
    hull() {
        outline(0,0);
        outline(0,h-bevel-0.02);
        outline(bevel,h-0.02);
    }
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
            // Solid end rail carries the upper pair of screws above the PCB.
            translate([-2,78.5,0]) panel(w+4,top-78.5,depth,4);
            // Sloped shoulders stay clear of both side connectors.
            linear_extrude(depth) polygon([[1,40],[-2,40],[-5,43],[-5,53],[1,59]]);
            translate([w,0,0]) linear_extrude(depth)
                polygon([[-1,50.6],[3.6,50.6],[5.2,52.2],[5.2,55],[-1,61.2]]);
        }
        if (front) {
            translate([9,35,0.8]) cube([10,9,depth]);
            translate([1.25,60,1.25]) cube([15,15.5,depth]);
        }
        translate([1.25,12.75,z+wall]) cube([w-2.5,body-12.75-wall,depth]);
        if (!front) {
            translate([1.25,40,wall]) cube([w-2.5,body-40-wall,depth]);
            translate([17,35,z+0.9]) cube([26,6,depth]);
            // Recessed guide marks leave the cartridge envelope unchanged.
            translate([0,0,z-0.05]) linear_extrude(0.40) {
                for (s=[0,1]) translate([s*w,0]) scale([1-2*s,1,1])
                    polygon([[5,32],[6,32],[6,25],[18,13],[18,11],[5,24]]);
                translate([w/2,9]) polygon([[-5,4],[0,0],[5,4],[0,2]]);
            }
            // Status light exits sideways below the opaque battery floor.
            translate([w-2,59,depth-4.6]) cube([9,4.8,4.2]);
            // Open the floor over the 5.5 mm PH2.0 header and mated plug.
            // The tray wall beneath still covers the pouch.
            translate([43.5,50.5,-0.2]) cube([11.5,14,wall+0.3]);
        }
        translate([3.5,-1,z+wall]) cube([w-7,14,seam]);
        translate([w-2,39.9,front ? depth-0.7 : depth-3.95]) cube([10,10.6,5]);
        translate([w-2,56.7,depth+(front ? 1.25 : -1.25)])
            rotate([0,90,0]) cylinder(d=2.4,h=10);
        translate([-2,60.7,front ? depth-2.8 : depth-0.65]) cube([4,14.6,4]);
        if (front) {
            translate([0,68,-0.1]) cylinder(r=4,h=depth+1);
            for(t=[["REPLICANT",64,5.1],["By DanimanX",56.5,3.2]])
                translate([w/2,t[1],-0.01]) mirror([1,0,0])
                    linear_extrude(0.55) text(t[0],size=t[2],halign="center",font="Liberation Sans:style=Bold");
            translate([12,82,-0.1]) panel(w-24,9,0.7,2.8);
            for(x=[0:5]) translate([15+x*5.4,45,-0.1])
                linear_extrude(0.6) polygon([[0,0],[3,0],[6,5],[3,5]]);
        }
        // Hollow the end rail between screw columns.
        translate([13,80.5,wall]) panel(w-26,top-83,depth,2.5);
        // Pass the PH2.0 plug and lead from the end rail to J4 above the PCB.
        if (!front) translate([37,76.5,wall]) cube([8,6,depth]);
        holes(frame_screws,depth,front ? 2.4 : 1.7);
    }
    for (x=[1.2,w-2.2],y=[16,31])
        translate([x,y,z+wall-0.1]) cube([1,5,seam-wall-0.575+0.1]);
}

module back() {
    difference() {
        union() {
            translate([0,0,tray.z-0.1]) frame(false);
            translate([x0,y0,0]) panel(tray.x,tray.y,tray.z,6,1);
        }
        translate([(w-pack.x)/2-gap,y0+wall,-0.1])
            cube([pack.x+2*gap,pack.y+2*gap,tray.z-wall+0.1]);
        translate([x0,y0,0]) holes(lid_screws,7,1.7);
        // PH2.0 plug exit into the end rail. The pack lead plugs directly into J4.
        translate([16,83,tray.z-wall-0.1]) panel(8,7,2*wall+0.2,0.7);
    }
}

// Recessed graphics. Paint-fill the monogram and the two narrow signal strips.
lid_h = 2.2;
module lid() {
    a=tray.x; b=tray.y;
    difference() {
        panel(a,b,lid_h,6,1.2);
        holes(lid_screws,lid_h,2.4);
        holes(lid_screws,0.65,4.4,lid_h-0.55);
        translate([0,0,lid_h-0.45]) linear_extrude(0.6) {
            // Split R monogram, cut on the same bias as the grip channels.
            translate([a/2-12,22]) {
                polygon([[0,0],[6,19],[21,19],[24,15],[22,9],[16,6],[21,0],
                    [14,0],[10,10],[16.5,10],[18,14],[10,14],[5.5,0]]);
                polygon([[-5,0],[1,19],[4,19],[-2,0]]);
            }
            translate([a/2,13]) text("R E P L I C A N T",size=4.5,halign="center",
                font="Liberation Sans:style=Bold");
            for (s=[0,1]) translate([s*a,0]) scale([1-2*s,1,1]) {
                polygon([[7,12],[7,40],[13,46],[30,46],[28,44],[14,44],[9,39],[9,14]]);
                for(i=[0:3]) translate([12,18+i*5])
                    polygon([[0,0],[7,0],[10,2.2],[3,2.2]]);
                polygon([[11,7],[29,7],[31,9],[13,9]]);
            }
        }
        translate([a/2-7,6.8,lid_h-0.7]) panel(14,2.4,1,1);
        translate([a/2-7,b-7,lid_h-0.7]) panel(14,2.4,1,1);
    }
}

// Print the removable lid flat, graphics up. Support the rear bridge.
translate([6,0,0]) frame(true);
translate([w*2+42,0,0]) mirror([1,0,0]) back();
translate([1,102,0]) lid();
