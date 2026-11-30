package io.github.tancan1998.umusic;

import android.content.Context;
import android.os.Bundle;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;

/**
 * Structural gate for every resolution record, whatever its source.
 *
 * <p>The database is unsigned and can arrive over the network, so a class name is never
 * trusted on its own. Before a role is used, the class is loaded and checked against the
 * shape that role requires. A record that fails is treated as missing, which sends the
 * caller back to discovery instead of hooking an unrelated class.
 */
final class HostValidator {
    private final ClassLoader loader;
    private final Class<?> basePackage;
    private final Class<?> settingProvider;
    private final Class<?> settingEvent;

    HostValidator(ClassLoader loader,Class<?> basePackage,Class<?> settingProvider,Class<?> settingEvent){
        this.loader=loader;
        this.basePackage=basePackage;
        this.settingProvider=settingProvider;
        this.settingEvent=settingEvent;
    }

    Class<?> resolve(String role,String className){
        if(className==null||className.isEmpty())return null;
        try{
            Class<?> type=Class.forName(className,false,loader);
            return accepts(role,type)?type:null;
        }catch(Throwable t){return null;}
    }

    /** True when this role has a structural rule; unknown roles are not judged here. */
    boolean known(String role){
        return "settings.drawer".equals(role)||"settings.page".equals(role)
                ||"settings.carrier".equals(role)||"splash.gate".equals(role);
    }

    boolean accepts(String role,Class<?> type){
        if(type==null)return false;
        switch(role){
            case "settings.drawer":
            case "settings.page":
                return concrete(type)&&basePackage.isAssignableFrom(type)
                        &&hasConstructor(type,Context.class,settingEvent,Bundle.class);
            case "settings.carrier":
                return concrete(type)&&settingProvider.isAssignableFrom(type)
                        &&hasConstructor(type,Context.class,settingEvent,String.class);
            case "splash.gate":
                return concrete(type)&&hasMethod(type,int.class)&&hasBooleanMethod(type);
            default:
                return false;
        }
    }

    private static boolean concrete(Class<?> type){
        return !type.isInterface()&&!Modifier.isAbstract(type.getModifiers());
    }

    private static boolean hasConstructor(Class<?> type,Class<?>... params){
        try{type.getDeclaredConstructor(params);return true;}
        catch(Throwable t){return false;}
    }

    /** One no-argument instance method returning int: the splash decision. */
    /** Counts every no-argument method of that return type; the gate mixes static and not. */
    private static boolean hasMethod(Class<?> type,Class<?> returnType){
        int found=0;
        for(Method m:type.getDeclaredMethods()){
            if(m.getParameterCount()!=0)continue;
            if(m.getReturnType()==returnType)found++;
        }
        return found==1;
    }

    private static boolean hasBooleanMethod(Class<?> type){
        int found=0;
        for(Method m:type.getDeclaredMethods()){
            if(m.getParameterCount()!=0)continue;
            if(m.getReturnType()==boolean.class)found++;
        }
        return found>=1;
    }

    /** Resolves a stored method signature such as {@code a()I} on an already validated class. */
    Method method(Class<?> type,String signature){
        if(type==null||signature==null||signature.isEmpty())return null;
        int open=signature.indexOf('(');
        int close=signature.indexOf(')');
        if(open<=0||close<open)return null;
        String name=signature.substring(0,open);
        String params=signature.substring(open+1,close);
        String ret=signature.substring(close+1);
        Class<?>[] types=params.isEmpty()?new Class<?>[0]:parseParams(params);
        if(types==null)return null;
        try{
            Method m=type.getDeclaredMethod(name,types);
            if(!describe(m.getReturnType()).equals(ret))return null;
            return m;
        }catch(Throwable t){return null;}
    }

    private Class<?>[] parseParams(String params){
        String[] parts=params.split(",");
        Class<?>[] out=new Class<?>[parts.length];
        for(int i=0;i<parts.length;i++){
            try{out[i]=primitiveOrClass(parts[i].trim());}
            catch(Throwable t){return null;}
        }
        return out;
    }

    private Class<?> primitiveOrClass(String name)throws Exception{
        switch(name){
            case "int":return int.class;
            case "boolean":return boolean.class;
            case "long":return long.class;
            case "void":return void.class;
            case "android.app.Activity":return Class.forName("android.app.Activity",false,loader);
            default:return Class.forName(name,false,loader);
        }
    }

    private static String describe(Class<?> type){
        if(type==int.class)return "I";
        if(type==boolean.class)return "Z";
        if(type==long.class)return "J";
        if(type==void.class)return "V";
        return "L"+type.getName().replace('.','/')+";";
    }
}
